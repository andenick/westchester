# ETL: Tile + Basemap Build Scripts

Scripts that produce the PMTiles artifacts consumed by the public sidewalk
webmap. The artifacts themselves are gitignored (`*.pmtiles`); only the
build logic is committed.

## Prerequisites

- WSL Ubuntu with `tippecanoe` >= 2.80 and `pmtiles` >= 1.30 on `PATH`.
- Python env with `geopandas` (for `build_tiles.py` reprojection).

## Scripts

### `build_tiles.py` — Sidewalk PMTiles

Converts the v5.3 sidewalk GeoJSON (EPSG:2260) to EPSG:4326, then runs
`tippecanoe` to produce `westchester-sidewalks.pmtiles`. Invoke as a
module or via the helper function `build_sidewalk_tiles()`.

### `build_basemap.sh` — NY-metro basemap clip

Streams a Protomaps daily planet build and writes a bbox-clipped subset
covering NYC + Westchester + lower Hudson Valley + Long Island Sound.

```bash
# From project root, default URL (2026-05-28 build) and output path:
wsl bash Technical/src/etl/build_basemap.sh

# Override with a fresher daily build:
wsl bash Technical/src/etl/build_basemap.sh \
  https://build.protomaps.com/20260601.pmtiles
```

Find the most recent build at <https://build.protomaps.com/> — files are
named `YYYYMMDD.pmtiles`. A `curl -sI` against a candidate URL confirms
existence (HTTP 200 + `content-length` of ~130 GB).

**bbox:** `-74.6,40.7,-73.4,41.6`
**maxzoom:** 15
**Expected output:** 1-4 GB, 5-30 min runtime depending on Protomaps
egress speed.

Verify with:

```bash
wsl pmtiles show Technical/src/webmap/public/data/ny-metro-basemap.pmtiles
```
