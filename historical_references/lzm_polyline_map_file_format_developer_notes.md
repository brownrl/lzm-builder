# LZM / Polyline Map File Format – Developer Notes

These notes summarize the on-device format used by `PolyMapFile.c` / `PolyMapFile.h` and are intended to help open‑source contributors generate **bit‑exact** map files.

---

## 1) High‑level layout

All integers are **little‑endian**.

```
+-----------------------------+
| Header (16 bytes)           |
+-----------------------------+
| Section 1: Tile Directory   |
+-----------------------------+
| Section 2: Tile→String IDs  |
+-----------------------------+
| Section 3: String Index     |
+-----------------------------+
| Section 4: Polyline Data    |
+-----------------------------+
```

**Header (16 bytes)**
- `uint32 section1_offset`
- `uint32 section2_offset`
- `uint32 section3_offset`
- `uint32 section4_offset`

All other offsets in the file are **relative to the start of their respective section** (see details below).

---

## 2) Tiling scheme

- Earth is partitioned into a grid of **0.01° × 0.01°** tiles. In firmware, this is `GRID_FACTOR = 0.01` and `INVERSE_GRID_FACTOR = 100`.
- Tiles are numbered **row‑major**: south→north rows, west→east columns.
- Given a geo point, the device computes a **tile index** and multiplies it by 6 to get the byte index into Section 1 (each tile directory entry is 6 bytes).
  - The device normalizes coordinates and uses `angleDegreesDifference` for robust wraparound.

> Device function: `PolylineMapData_tileIndexForGeoPoint()` returns `index * 6` where `index = rows*Ncols + cols`.

---

## 3) Section 1 – Tile Directory

For **every tile** in the bounding box, there is a fixed 6‑byte entry:

```
struct TileDirectoryEntry {
    uint32 seek_offset_into_section2; // per‑tile list of polyline strings
    uint16 num_strings_in_tile;       // ≤ 7
};
```

- The device seeks to: `section1_offset + (tile_index * 6)` to read this entry.
- `num_strings_in_tile` is the number of **polyline strings** present for that tile (capped at 7 on device).

---

## 4) Section 2 – Tile → String ID list

Each tile’s local list starts at `section2_offset + seek_offset_into_section2` and contains `num_strings_in_tile` items. Each item is 5 bytes:

```
struct TileStringRef {
    uint32 string_id;   // “grid_way_id” in firmware
    uint8  type_code;   // minor rendering/type info
};
```

- `string_id` is **not a byte offset**. It is the **ordinal index** into the global String Index table in Section 3.
- Rendering type mapping on device re‑codes trail values:
  - `type_code 90` → internal **footpath (5)**
  - `type_code 99` → internal **bikepath (6)**
  - Other road types map as emitted.

> The device sorts and filters these entries for memory prioritization, but the **on‑disk order** is as written by the encoder.

---

## 5) Section 3 – Global String Index (6 bytes per string)

This is a contiguous table of **all polyline strings referenced anywhere**. Entry `i` is located at:

```
section3_offset + (i * 6)
```

Each entry is:

```
struct StringIndexEntry {
    uint32 data_seek_offset;  // byte offset into Section 4
    uint16 data_length_bytes; // length of this string’s payload in Section 4
};
```

- Device lookup flow:
  1) From Section 2 read `string_id`.
  2) Seek to `section3_offset + (string_id * 6)`.
  3) Read `data_seek_offset` and `data_length_bytes`.

---

## 6) Section 4 – Polyline String payload

A **polyline string** is a small container holding `N` polyline segments (each a sequence of coordinates). Layout:

```
uint16 number_of_polylines;
repeat number_of_polylines times:
    uint8  point_count;               // 1..255
    byte[] encoded_coordinates;       // variable, see below
```

### 6.1) Coordinate encoding (PolylineEncoder/Decoder)

- Coordinates are 1e‑5 degree fixed‑point (C++ `roundf` semantics — *half‑away‑from‑zero*).
- Within a **polyline string**:
  - The **very first coordinate** of the **first polyline segment** is stored as two **absolute 32‑bit signed integers**: `lat_i`, then `lon_i` (LE).
  - All subsequent coordinates are deltas from the previous (or from a shared base), encoded with **zig‑zag + 7‑bit varints** in the order: `Δlat`, `Δlon`.
  - For subsequent segments in the same string, encoding reuses a **shared base** equal to the first coordinate of the first segment; the first point of later segments is therefore encoded as a delta from that base using varints.

> On device, `PolylineDecoder_initalizeSimple()` is used for the first point, then `PolylineDecoder_initWithBaseCoordinate()` after the base is known. Re‑encoding on device uses `PolylineEncoder_initWithBaseCoordinate()` with the same base so deltas remain consistent.

---

## 7) Type codes (writer → device)

The on‑disk `type_code` in Section 2 is a compact rendering hint. The device maps these to internal enums:

```
On‑disk → Device internal
---------------------------------
0 (service)        → 0 service
1 (primary/major)  → 1 major
2 (motorway)       → 2 highway
3 (tertiary)       → 3 tertiary/residential bucket
4 (residential)    → 4 residential
90 (foot trail)    → 5 footpath
99 (bike trail)    → 6 bikepath
```

The device then derives a **priority** for memory pressure (highways first, then primary, tertiary, residential, bike, foot, service).

---

## 8) Bounding boxes & base coordinate

- A map file covers a rectangular **full map bounding box**. The firmware computes tile counts from this box.
- When filtering for the current viewport, the device sets `baseCoordinate` to the **first decoded point** of a string, then **re‑encodes** only the points that fall inside the current visible polygon, preserving the base so encoded bytes remain consistent.

---

## 9) Notes for encoders (to remain bit‑exact)

1) **Endianness**: all integers little‑endian.
2) **Rounding**: replicate C++ `roundf` (half‑away‑from‑zero) before casting to 1e‑5 fixed‑point integers.
3) **Tile order**: write Section 1 entries in **row‑major** (south→north outer loop, west→east inner loop) so `index = row * cols + col` matches device math.
4) **Section 2 `string_id`**: this must be the **ordinal** in the global Section 3 table (starting at 0). Don’t write a byte offset here.
5) **Section 3**: entry size is **6 bytes**; device multiplies `string_id * 6` to seek.
6) **Polyline string payload**: prefix with `uint16 number_of_polylines`. For each polyline, write `uint8 point_count`, then coordinates using the shared‑base scheme described above.
7) **Trail types**: if you use `type_code 90` (foot) or `99` (bike), the device will remap them internally; that’s expected.

