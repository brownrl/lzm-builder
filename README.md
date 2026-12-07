# Lezyne LZM Builder

A standalone Python tool for building Lezyne GPS `.lzm` offline maps from OpenStreetMap road and trail data. It includes the interactive OSM grid page, the LZM analyzer, sample data, and the original builder tests.

## Install

Python 3.8 or newer is required.

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
~~~

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

The `osmium` Python package is installed automatically. The optional `--extraction` mode also needs the Osmium command line tool (`osmium-tool` on Debian/Ubuntu, or `brew install osmium-tool` on macOS).

## Build a map

Pass the input OSM or PBF file and a bounding box in south,west,north,east order:

~~~bash
lzm-builder --osm region.osm.pbf --bbox 50.45,5.90,50.60,6.20 --verbose
~~~

To use a PBF filename that contains the four bounds, use `--bbox auto`. The grid page creates names in this format.

~~~bash
lzm-builder --osm osm_50.40_5.80_50.60_6.00_1_1_grid.osm --bbox auto
~~~

For a large regional PBF, `--extraction` asks Osmium to make a smaller temporary PBF before the builder parses it:

~~~bash
lzm-builder --osm belgium-latest.osm.pbf --bbox 50.45,5.90,50.60,6.20 --extraction
~~~

The output `.lzm` file is written to the current directory. Useful options include `--keep-service`, `--keep-sidewalks`, `--epsilon`, and `--opt`.

The Python API is also available:

~~~python
from lzm_builder import BoundingBox, LZMBuilder

area = BoundingBox(south=50.45, west=5.90, north=50.60, east=6.20)
output_path = LZMBuilder().from_osm('region.osm.pbf', area)
print(output_path)
~~~

## Get OSM data

### Interactive grid page

Open [tools/osm-grid.html](tools/osm-grid.html) in a browser. Draw an area or load a GPX track; the page creates a resumable Bash script that fetches highway data from Overpass. The basemap and Leaflet library need an internet connection. The generated script uses HTTPS, retries failed requests, downloads to a temporary file, and only keeps complete OSM XML responses.

The page currently spaces Overpass requests by 30 seconds. That is intentionally conservative, but makes large selections slow: the wait alone is about 30 minutes for 60 cells. The [Overpass public instance guidance](https://dev.overpass-api.de/overpass-doc/en/preface/commons.html) recommends using data extracts for bulk work and gives broad fair-use guidelines of about 10,000 requests and 1 GB of downloads per day.

### Faster options for larger areas

- **One trip or a one-off area:** request an OSM PBF for a custom bounding box or polygon from [BBBike extracts](https://extract.bbbike.org/extract.html). BBBike says extracts usually take 2–7 minutes to prepare, are updated daily, and are delivered by email or listed on its status page. Choose PBF format, then build directly from the downloaded file.
- **Repeat maps in the same region:** download a regional PBF once from [Geofabrik](https://www.geofabrik.de/en/data/download.html), keep it locally, and reuse it. Most regional files are updated daily. The builder's `--extraction` option cuts out the requested area locally, avoiding a long chain of small Overpass requests.
- **Many map areas from one local PBF:** Osmium can create multiple geographic extracts in one command using a JSON config. This avoids rereading or redownloading a regional source separately for each area. See the [osmium extract manual](https://docs.osmcode.org/osmium/latest/osmium-extract.html) for the config format.

For example, write `extracts.json` with one entry per desired cell; the output names carry the bounds for `--bbox auto`:

~~~json
{
  "directory": "extracts",
  "extracts": [
    {
      "output": "osm_50.40_5.80_50.60_6.00.osm.pbf",
      "bbox": [5.80, 50.40, 6.00, 50.60]
    }
  ]
}
~~~

Then extract the cells from the cached regional file and build each LZM locally:

~~~bash
osmium extract --config extracts.json belgium-latest.osm.pbf
for osm in extracts/*.osm.pbf; do lzm-builder --osm "$osm" --bbox auto; done
~~~

Example for one local cut; Osmium uses west,south,east,north order:

~~~bash
osmium extract --bbox 5.90,50.45,6.20,50.60 belgium-latest.osm.pbf --output area.osm.pbf
lzm-builder --osm area.osm.pbf --bbox 50.45,5.90,50.60,6.20
~~~

Use the grid page when you want small independent downloads. Use a custom PBF or a cached regional PBF when you want to avoid waiting through the per-cell requests.

## Historical reference files

The [`historical_references/`](historical_references/) directory contains two files supplied anonymously to the repository maintainer. Their claimed Lezyne origin has not been verified. The maintainer considers them credible and useful background: the builder developed here has produced correct LZM files. They are not imported by the maintained package under `src/lzm_builder/`.

## Included tools and tests

- `tools/osm-grid.html` — plan a region or GPX route and generate an Overpass download script.
- `tools/analyze_lzm.py map.lzm` — inspect the sections and offsets in an LZM file.
- `tests/data/belgium_sample.osm.pbf` — small PBF fixture used by the integration tests.
- `./run_tests.sh` — run the included builder checks. The extraction tests also require the Osmium command line tool.

## Data attribution and license

The builder code is released under the Unlicense; see [LICENSE](LICENSE). OpenStreetMap data is separate from the code. Attribute OSM data as **© OpenStreetMap contributors** and follow the [OpenStreetMap copyright and ODbL terms](https://www.openstreetmap.org/copyright) and the terms of the extract provider. The included Belgium sample PBF is OSM-derived data and is subject to those data terms.
