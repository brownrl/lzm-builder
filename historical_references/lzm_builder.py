
from typing import List, Tuple, Dict, Optional
import struct, math, argparse, sys, io, os

def round_away_from_zero(x: float) -> int:
    if x >= 0:
        return int(math.floor(x + 0.5))
    else:
        return int(math.ceil(x - 0.5))

class Coordinate:
    __slots__ = ("lat","lon")
    def __init__(self, lat: float, lon: float):
        self.lat = lat
        self.lon = lon

class BoundingBox:
    __slots__ = ("north","east","south","west")
    def __init__(self, south: float, west: float, north: float, east: float):
        self.north = north
        self.east  = east
        self.south = south
        self.west  = west

def bbox_include(b: 'BoundingBox', c: 'Coordinate') -> None:
    if b.north < c.lat: b.north = c.lat
    if b.east  < c.lon: b.east  = c.lon
    if b.south > c.lat: b.south = c.lat
    if b.west  > c.lon: b.west  = c.lon

def bbox_contains(b: 'BoundingBox', c: 'Coordinate') -> bool:
    if b.south > c.lat: return False
    if b.west  > c.lon: return False
    if b.north < c.lat: return False
    if b.east  < c.lon: return False
    return True

def bbox_overlap(r1: 'BoundingBox', r2: 'BoundingBox') -> bool:
    no = (r1.west  > r2.east  or r2.west  > r1.east or
          r1.south > r2.north or r2.south > r1.north)
    return not no

def angle_degrees_difference(a1: float, a2: float) -> float:
    return 180.0 - abs(abs(a1 - a2) - 180.0)

class PolylineEncoder:
    def __init__(self, buffer: bytearray, base: Optional[Coordinate]=None):
        self.buf = buffer
        self.cur = 0
        self.lastLatInit = False
        self.lastLonInit = False
        self.lastLat = 0
        self.lastLon = 0
        if base is not None:
            self.lastLat = round_away_from_zero(base.lat*1e5)
            self.lastLon = round_away_from_zero(base.lon*1e5)
            self.lastLatInit = True
            self.lastLonInit = True

    def _add_part(self, ll: int):
        if not self.lastLatInit:
            self.buf[self.cur:self.cur+4] = struct.pack("<i", ll)
            self.cur += 4
            self.lastLat = ll
            self.lastLatInit = True
            return
        if not self.lastLonInit:
            self.buf[self.cur:self.cur+4] = struct.pack("<i", ll)
            self.cur += 4
            self.lastLon = ll
            self.lastLonInit = True
            return
        b = ll << 1
        if ll < 0:
            b = (~b) & 0xFFFFFFFFFFFFFFFF
        chunks = []
        while b > 0:
            chunks.append(b & 0x7F)
            b >>= 7
        if not chunks:
            self.buf[self.cur] = 0
            self.cur += 1
            return
        for i in range(len(chunks)-1):
            self.buf[self.cur] = (chunks[i] | 0x80)
            self.cur += 1
        self.buf[self.cur] = chunks[-1]
        self.cur += 1

    def add_coord_int(self, lon_i: int, lat_i: int):
        if self.lastLat == 0 and self.lastLon == 0 and not (self.lastLatInit and self.lastLonInit):
            self._add_part(lat_i)
            self._add_part(lon_i)
            self.lastLat = lat_i
            self.lastLon = lon_i
            return
        dlat = lat_i - self.lastLat
        dlon = lon_i - self.lastLon
        self._add_part(dlat)
        self._add_part(dlon)
        self.lastLat = lat_i
        self.lastLon = lon_i

    def add_coord_float(self, lon_f: float, lat_f: float):
        lat_i = round_away_from_zero(lat_f*1e5)
        lon_i = round_away_from_zero(lon_f*1e5)
        self.add_coord_int(lon_i, lat_i)

def perpendicular_distance(p: Coordinate, a: Coordinate, b: Coordinate) -> float:
    A = p.lon - a.lon
    B = p.lat - a.lat
    C = b.lon - a.lon
    D = b.lat - a.lat
    dot = A*C + B*D
    len_sq = C*C + D*D
    if len_sq == 0.0:
        xx, yy = a.lon, a.lat
    else:
        param = dot / len_sq
        if param < 0 or (abs(a.lon-b.lon) <= 1e-6 and abs(a.lat-b.lat) <= 1e-6):
            xx, yy = a.lon, a.lat
        elif param > 1:
            xx, yy = b.lon, b.lat
        else:
            xx = a.lon + param*C
            yy = a.lat + param*D
    dx = p.lon - xx
    dy = p.lat - yy
    return math.sqrt(dx*dx + dy*dy)

def simplify(points: List[Coordinate], epsilon: float, opt_level: int) -> List[Coordinate]:
    if opt_level < 2 or len(points) <= 2:
        return points[:]
    dmax = 0.0
    index = 0
    for i in range(1, len(points)-1):
        d = perpendicular_distance(points[i], points[0], points[-1])
        if d > dmax:
            dmax = d
            index = i
    if dmax > epsilon:
        pre = simplify(points[:index+1], epsilon, opt_level)
        post = simplify(points[index:], epsilon, opt_level)
        return pre + post[1:]
    else:
        return [points[0], points[-1]]

class PolylineType:
    service     = 0
    RoadMajor   = 1
    RoadHighway = 2
    RoadTertiary= 3
    RoadNormal  = 4
    TrailFoot   = 90
    TrailBike   = 99

WAY_KEY_TO_TYPE = {
    "motorway":   PolylineType.RoadHighway,
    "motorway_link": PolylineType.RoadHighway,
    "trunk":      PolylineType.RoadMajor,
    "primary":    PolylineType.RoadMajor,
    "secondary":  PolylineType.RoadMajor,
    "tertiary":   PolylineType.RoadTertiary,
    "trunk_link": PolylineType.RoadTertiary,
    "tertiary_link": PolylineType.RoadTertiary,
    "unclassified": PolylineType.RoadNormal,
    "residential": PolylineType.RoadNormal,
    "living_street": PolylineType.RoadNormal,
    "bus_guideway": PolylineType.RoadNormal,
    "escape": PolylineType.RoadNormal,
    "raceway": PolylineType.RoadNormal,
    "road": PolylineType.RoadNormal,
    "busway": PolylineType.RoadNormal,
    "corridor": PolylineType.RoadNormal,
    "rest_area": PolylineType.RoadNormal,
    "path": PolylineType.TrailBike,
    "track": PolylineType.TrailBike,
    "cycleway": PolylineType.TrailBike,
    "pedestrian": PolylineType.TrailFoot,
    "footway": PolylineType.TrailFoot,
    "bridleway": PolylineType.TrailBike,
    "steps": PolylineType.TrailFoot,
    "service": PolylineType.service,
    "turning_circle": PolylineType.service,
    "turning_loop": PolylineType.service,
}

GROUP_ORDER = [
    PolylineType.RoadHighway,
    PolylineType.RoadMajor,
    PolylineType.RoadNormal,
    PolylineType.RoadTertiary,
    PolylineType.TrailBike,
    PolylineType.TrailFoot,
    PolylineType.service,
]

class O5MDecoder:
    NODE, WAY, REL = 0x10, 0x11, 0x12

    def __init__(self):
        self.table = bytearray(256*15000)
        self.tablesize = 0
        self.tablepos = 0
        self.prev_doc = {"id":0, "timestamp":0, "changeset":0}
        self.prev_node = {"ulon":0, "ulat":0}
        self.prev_way_ref = 0

    @staticmethod
    def _xunsigned(data: bytes, pos: int) -> Tuple[int,int]:
        d = 0
        npow = 1
        i = pos
        while i < len(data):
            b = data[i]
            d += (b & 0x7F)*npow
            i += 1
            if b < 0x80:
                break
            npow *= 0x80
        return d, i

    @staticmethod
    def _signed_delta(data: bytes, pos: int) -> Tuple[int,int]:
        d = 0
        m = 0x40
        i = pos
        first = True
        npow = -1 if (data[i] % 2) else 1
        while i < len(data):
            b = data[i] >> (1 if first else 0)
            first = False
            d += (b % m) * npow
            i += 1
            if data[i-1] < 0x80:
                break
            npow *= m
            m = 0x80
        if npow < 0:
            d -= 1
        return d, i

    def _parse_doc(self, buf: bytes, pos: int, prev_doc) -> Tuple[Dict, int]:
        doc = {"id":0,"version":0,"timestamp":0,"changeset":0,"uid":0,"user":None, "tags":{}}
        doc["id"] = prev_doc.get("id", 0)
        doc["timestamp"] = prev_doc.get("timestamp", 0)
        doc["changeset"] = prev_doc.get("changeset", 0)
        delta, pos = self._signed_delta(buf, pos)
        doc["id"] += delta
        if buf[pos] == 0x00:
            pos += 1
            doc["version"] = 0
            doc["timestamp"] = 0
            doc["changeset"] = 0
        else:
            v, pos = self._xunsigned(buf, pos)
            doc["version"] = v
            t, pos = self._signed_delta(buf, pos)
            doc["timestamp"] += t
            if doc["timestamp"] != 0:
                cs, pos = self._signed_delta(buf, pos)
                doc["changeset"] += cs
                if buf[pos] == 0:
                    pos += 1
                    uid, pos = self._xunsigned(buf, pos)
                    doc["uid"] = uid
                    if buf[pos] != 0:
                        raise ValueError("expected 0 after uid")
                    pos += 1
                    start = pos
                    while pos < len(buf) and buf[pos] != 0:
                        pos += 1
                    pos += 1
                    start2 = pos
                    while pos < len(buf) and buf[pos] != 0:
                        pos += 1
                    pos += 1
                    sl = buf[start2-(start-1):pos]
                    begin = self.tablepos*256
                    self.table[begin:begin+len(sl)] = sl
                    self.tablesize = min(self.tablesize+1, 15000)
                    self.tablepos = (self.tablepos+1)%15000
                else:
                    ntable, pos = self._xunsigned(buf, pos)
                    if ntable > self.tablesize:
                        raise ValueError("table number > size")
        return doc, pos

    def _parse_tags_into(self, buf: bytes, pos: int, end: int, tags_out: Dict[str,str]):
        local_pos = pos
        while local_pos < end:
            if buf[local_pos] == 0:
                begin = local_pos + 1
                k_start = begin
                while local_pos < end and buf[local_pos] != 0:
                    local_pos += 1
                local_pos += 1
                v_start = local_pos
                while local_pos < end and buf[local_pos] != 0:
                    local_pos += 1
                local_pos += 1
                sl = buf[begin:local_pos]
                start = self.tablepos*256
                self.table[start:start+len(sl)] = sl
                self.tablesize = min(self.tablesize+1,15000)
                self.tablepos = (self.tablepos+1)%15000
                k = buf[k_start:v_start-1].decode('utf-8', errors='ignore')
                v = buf[v_start:local_pos-1].decode('utf-8', errors='ignore')
                tags_out[k] = v
            else:
                ntable, local_pos = self._xunsigned(buf, local_pos)
                if ntable > self.tablesize:
                    raise ValueError("table number > size")
                idx = (self.tablepos - ntable) % 15000
                base = idx*256
                t = self.table[base:base+256]
                z = t.find(0)
                k = t[:z].decode('utf-8', errors='ignore')
                rest = t[z+1:]
                z2 = rest.find(0)
                if z2 == -1:
                    v = rest.decode('utf-8', errors='ignore')
                else:
                    v = rest[:z2].decode('utf-8', errors='ignore')
                tags_out[k] = v

    def iter_entities(self, f: io.BufferedReader):
        prev_doc = self.prev_doc
        prev_way_ref = self.prev_way_ref
        prev_node_ulon = self.prev_node["ulon"]
        prev_node_ulat = self.prev_node["ulat"]
        while True:
            b = f.read(1)
            if not b:
                break
            if b[0] != 0xFF:
                raise ValueError("Expected frame start 0xFF")
            t = f.read(1)
            if not t:
                break
            if t[0] == 0xFF:
                prev_doc = {"id":0,"timestamp":0,"changeset":0}
                prev_way_ref = 0
                prev_node_ulon = 0
                prev_node_ulat = 0
                t = f.read(1)
                if not t:
                    break
            etype = t[0]
            doclen = 0
            pow7 = 1
            while True:
                lb = f.read(1)
                if not lb:
                    raise EOFError
                doclen += (lb[0] & 0x7F) * pow7
                if lb[0] < 0x80:
                    break
                pow7 *= 0x80
            data = f.read(doclen)
            if len(data) != doclen:
                raise EOFError
            pos = 0
            doc, pos = self._parse_doc(data, pos, prev_doc)
            if etype == self.NODE:
                dlon, pos = self._signed_delta(data, pos)
                dlat, pos = self._signed_delta(data, pos)
                prev_node_ulon += dlon
                prev_node_ulat += dlat
                lon = prev_node_ulon / 1e7
                lat = prev_node_ulat / 1e7
                tags: Dict[str,str] = {}
                self._parse_tags_into(data, pos, len(data), tags)
                prev_doc = doc
                yield ("node", doc["id"], lat, lon, tags)
            elif etype == self.WAY:
                reflen, pos = self._xunsigned(data, pos)
                refbuf = data[pos:pos+reflen]
                pos += reflen
                tags: Dict[str,str] = {}
                self._parse_tags_into(data, pos, len(data), tags)
                wrefs = []
                rpos = 0
                while rpos < len(refbuf):
                    delta, rpos2 = self._signed_delta(refbuf, rpos)
                    prev_way_ref += delta
                    wrefs.append(prev_way_ref)
                    rpos = rpos2
                prev_doc = doc
                yield ("way", doc["id"], wrefs, tags)
            elif etype == self.REL:
                prev_doc = doc
                continue
            else:
                prev_doc = doc
                continue

class Polyline:
    __slots__=("coordinates",)
    def __init__(self): self.coordinates: List[Coordinate] = []

class GridTile:
    __slots__=(
        "bbox","hasPolylineData","hasCompressedData",
        "polys","counts","compressed","sizes"
    )
    def __init__(self, bbox: BoundingBox):
        self.bbox = bbox
        self.hasPolylineData = False
        self.hasCompressedData = False
        self.polys: Dict[int,List[Polyline]] = {t:[] for t in GROUP_ORDER}
        self.counts: Dict[int,int] = {t:0 for t in GROUP_ORDER}
        self.compressed: Dict[int,bytes] = {}
        self.sizes: Dict[int,int] = {}

def add_way_to_polylines(way_coords: List[Coordinate], ptype: int, tile: GridTile,
                         opt_level: int, epsilon: float):
    new_polylines: List[Polyline] = []
    new_poly = Polyline()
    last_added = False
    last_in = False
    last_coord = None
    added_this = 0
    for coord in way_coords:
        inside = bbox_contains(tile.bbox, coord)
        if inside and not last_added and last_coord is not None:
            new_poly.coordinates.append(last_coord)
            added_this += 1
        if inside or last_in:
            new_poly.coordinates.append(coord)
            last_added = True
            added_this += 1
            if added_this >= 254:
                added_this = 0
                new_polylines.append(new_poly)
                new_poly = Polyline()
                new_poly.coordinates.append(coord)
        else:
            last_added = False
            if len(new_poly.coordinates) > 0:
                new_polylines.append(new_poly)
                new_poly = Polyline()
        last_in = inside
        last_coord = coord
    if len(new_poly.coordinates) > 0:
        new_polylines.append(new_poly)

    if not new_polylines:
        return

    for poly in new_polylines:
        did_merge = False
        if opt_level > 0:
            for existing in tile.polys[ptype]:
                if (angle_degrees_difference(existing.coordinates[-1].lat, poly.coordinates[0].lat) <= 1e-5 and
                    angle_degrees_difference(existing.coordinates[-1].lon, poly.coordinates[0].lon) <= 1e-5):
                    for i in range(1, len(poly.coordinates)):
                        existing.coordinates.append(poly.coordinates[i])
                    did_merge = True
                    break
                if (angle_degrees_difference(existing.coordinates[0].lat, poly.coordinates[-1].lat) <= 1e-5 and
                    angle_degrees_difference(existing.coordinates[0].lon, poly.coordinates[-1].lon) <= 1e-5):
                    for i in range(len(poly.coordinates)-2, -1, -1):
                        existing.coordinates.insert(0, poly.coordinates[i])
                    did_merge = True
                    break
                if (angle_degrees_difference(existing.coordinates[-1].lat, poly.coordinates[-1].lat) <= 1e-5 and
                    angle_degrees_difference(existing.coordinates[-1].lon, poly.coordinates[-1].lon) <= 1e-5):
                    for i in range(len(poly.coordinates)-2, -1, -1):
                        existing.coordinates.append(poly.coordinates[i])
                    did_merge = True
                    break
                if (angle_degrees_difference(existing.coordinates[0].lat, poly.coordinates[0].lat) <= 1e-5 and
                    angle_degrees_difference(existing.coordinates[0].lon, poly.coordinates[0].lon) <= 1e-5):
                    for i in range(1, len(poly.coordinates)):
                        existing.coordinates.insert(0, poly.coordinates[i])
                    did_merge = True
                    break
        if not did_merge and len(poly.coordinates) > 0:
            poly.coordinates = simplify(poly.coordinates, epsilon, opt_level)
            tile.polys[ptype].append(poly)

    tile.hasPolylineData = True
    for t in GROUP_ORDER:
        tile.counts[t] = len(tile.polys[t])

def compress_polylines(polys: List[Polyline]) -> Tuple[bytes, int]:
    tmp = bytearray(8000)
    wpos = 0
    first = True
    base = None
    for poly in polys:
        if len(poly.coordinates) > 255:
            raise ValueError("Polyline >255 points")
        if wpos >= len(tmp):
            raise ValueError("Buffer overflow")
        tmp[wpos] = len(poly.coordinates)
        wpos += 1
        if first:
            base = poly.coordinates[0]
            enc = PolylineEncoder(tmp, None)
            first = False
        else:
            enc = PolylineEncoder(tmp, base)
        for c in poly.coordinates:
            enc.add_coord_float(c.lon, c.lat)
        wpos += enc.cur
    return (bytes(tmp[:wpos+0]), wpos)

def build_lzm_from_o5m(o5m_path: str, bbox: BoundingBox,
                       keep_service: bool, keep_sidewalks: bool,
                       epsilon: float, opt_level: int, verbose: bool) -> str:
    nodes: Dict[int, Coordinate] = {}
    ways_to_include: List[Tuple[int,int,List[int],int,BoundingBox]] = []
    dec = O5MDecoder()
    if verbose: print(f"Parsing {o5m_path}")
    with open(o5m_path, "rb") as f:
        for ent in dec.iter_entities(f):
            if ent[0] == "node":
                _, nid, lat, lon, tags = ent
                nodes[nid] = Coordinate(lat, lon)
            elif ent[0] == "way":
                _, wid, refs, tags = ent
                is_area = False
                is_parking = (tags.get("service") == "parking_aisle")
                is_driveway = (tags.get("service") == "driveway")
                is_private = (tags.get("access") == "private")
                is_sidewalk = (tags.get("footway") == "sidewalk")
                is_crosswalk = (tags.get("footway") == "crossing")
                if tags.get("area") == "yes":
                    is_area = True
                highway = tags.get("highway")
                ptype = None
                if highway is not None:
                    if highway == "footway" and tags.get("bicycle") == "yes":
                        ptype = PolylineType.TrailBike
                    elif highway == "motorway" and tags.get("bicycle") == "yes":
                        ptype = PolylineType.RoadMajor
                    else:
                        ptype = WAY_KEY_TO_TYPE.get(highway)
                if highway == "path":
                    pass
                if ptype is None and highway == "service":
                    ptype = PolylineType.service
                skip = False
                if is_area: skip = True
                if not keep_service and ptype == PolylineType.service and (is_parking or is_private):
                    skip = True
                if not keep_sidewalks and highway == "footway" and (is_sidewalk or is_crosswalk):
                    skip = True
                if ptype is None:
                    continue
                if skip:
                    continue
                bb = None
                for r in refs:
                    c = nodes.get(r)
                    if c is None: continue
                    if bb is None:
                        bb = BoundingBox(c.lat, c.lon, c.lat, c.lon)
                    else:
                        bbox_include(bb, c)
                if bb is None:
                    continue
                if bbox_overlap(bb, bbox):
                    ways_to_include.append((wid, ptype, refs, ptype, bb))

    south, west, north, east = bbox.south, bbox.west, bbox.north, bbox.east
    htiles = int(round((east - west)*100.0))
    vtiles = int(round((north - south)*100.0))

    grid: List[List[GridTile]] = []
    for x in range(htiles):
        col = []
        for y in range(vtiles):
            tbox = BoundingBox(south + y*0.01, west + x*0.01, south + (y+1)*0.01, west + (x+1)*0.01)
            col.append(GridTile(tbox))
        grid.append(col)

    for (_, ptype, refs, _, bb) in ways_to_include:
        south_i = max(0, int(math.floor(angle_degrees_difference(bb.south, south)*100))-1)
        west_i  = max(0, int(math.floor(angle_degrees_difference(bb.west, west)*100))-1)
        height  = int(math.ceil(angle_degrees_difference(bb.north, bb.south)*100))
        width   = int(math.ceil(angle_degrees_difference(bb.east, bb.west)*100))
        north_i = min(vtiles-1, south_i + height + 1)
        east_i  = min(htiles-1, west_i  + width  + 1)
        coords: List[Coordinate] = []
        for r in refs:
            c = nodes.get(r)
            if c is not None:
                coords.append(c)
        if not coords:
            continue
        for y in range(south_i, north_i+1):
            for x in range(west_i, east_i+1):
                add_way_to_polylines(coords, ptype, grid[x][y], opt_level, epsilon)

    outname = f"mf_{south:.2f}_{west:.2f}_{north:.2f}_{east:.2f}.lzm"
    with open(outname, "wb") as out:
        section1_off = 16
        section2_off = 0
        section3_off = 0
        section4_off = 0
        out.write(struct.pack("<IIII", section1_off, section2_off, section3_off, section4_off))

        file_offset = 0
        for y in range(vtiles):
            for x in range(htiles):
                tile = grid[x][y]
                num_groups = 0
                for t in GROUP_ORDER:
                    if len(tile.polys[t]) > 0 or tile.sizes.get(t,0) > 0:
                        num_groups += 1
                out.write(struct.pack("<IH", file_offset, num_groups))
                file_offset += num_groups * 5

        section2_off = out.tell()
        file_offset = 0
        for y in range(vtiles):
            for x in range(htiles):
                tile = grid[x][y]
                for t in GROUP_ORDER:
                    if len(tile.polys[t]) > 0 or tile.sizes.get(t,0) > 0:
                        out.write(struct.pack("<IB", file_offset, t))
                        file_offset += 1

        section3_off = out.tell()
        file_offset = 0
        for y in range(vtiles):
            for x in range(htiles):
                tile = grid[x][y]
                for t in GROUP_ORDER:
                    if len(tile.polys[t]) > 0 or tile.sizes.get(t,0) > 0:
                        if t not in tile.compressed:
                            data, size = compress_polylines(tile.polys[t])
                            tile.compressed[t] = data
                            tile.sizes[t] = size
                            tile.counts[t] = len(tile.polys[t])
                        size = tile.sizes[t]
                        out.write(struct.pack("<IH", file_offset, size))
                        file_offset += size + 2

        section4_off = out.tell()
        for y in range(vtiles):
            for x in range(htiles):
                tile = grid[x][y]
                for t in GROUP_ORDER:
                    if t in tile.compressed:
                        out.write(struct.pack("<H", tile.counts[t] & 0xFFFF))
                        out.write(tile.compressed[t])

        out.seek(4)
        out.write(struct.pack("<III", section2_off, section3_off, section4_off))

    return outname

def main():
    import argparse
    ap = argparse.ArgumentParser(description="Build LZM from O5M (bit-exact to C++ layout).")
    ap.add_argument("--o5m", required=True, help="Path to input .o5m file")
    ap.add_argument("--bbox", required=True, help="south,west,north,east (decimal degrees)")
    ap.add_argument("--keep-service", action="store_true", help="Keep service=*, private/parking_aisle")
    ap.add_argument("--keep-sidewalks", action="store_true", help="Keep footway=sidewalk/crossing")
    ap.add_argument("--epsilon", type=float, default=0.00002, help="RDP epsilon (default 2e-5)")
    ap.add_argument("--opt", type=int, default=2, help="Optimization level (0/1/2). 2=RDP+merge")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    s,w,n,e = map(float, args.bbox.split(","))
    bbox = BoundingBox(s,w,n,e)
    outname = build_lzm_from_o5m(
        o5m_path=args.o5m,
        bbox=bbox,
        keep_service=args.keep_service,
        keep_sidewalks=args.keep_sidewalks,
        epsilon=args.epsilon,
        opt_level=args.opt,
        verbose=args.verbose
    )
    print(f"Generated {outname}")

if __name__ == "__main__":
    main()
