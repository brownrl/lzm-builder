# LZM tools

## Interactive OSM grid downloader (`osm-grid.html`)

Open this static page in a browser to draw an area or load a GPX track. It creates a Bash script that fetches highway ways and their nodes from the public Overpass API in geographic cells.

- Cell size can be changed in the page; the maximum selection is 200 cells.
- Queries use five decimal places. Output filenames retain the bounds so the builder can use `--bbox auto`.
- The generated script uses HTTPS and cURL. It retries failed HTTP requests, downloads to a `.part` file, checks for complete OSM XML, and skips valid existing files.
- It waits 30 seconds between successful cell downloads. Large areas therefore take a while. For bulk use, consider a custom PBF from BBBike or a cached regional PBF from Geofabrik; the project README documents that workflow.
- The Leaflet library and OSM basemap tiles load from the internet; the page itself is static.

After installing the project, convert downloaded XML tiles to LZM files from the directory containing the `.osm` files:

~~~bash
for osm in *.osm; do lzm-builder --osm "$osm" --bbox auto --verbose; done
~~~

## LZM analyzer (`analyze_lzm.py`)

Prints the section offsets, tile directory entries, and a sample of compressed polyline data:

~~~bash
python tools/analyze_lzm.py path/to/map.lzm
~~~
