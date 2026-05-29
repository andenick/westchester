"""Build downloadable export formats from the v5.3 sidewalk GeoJSON.

Writes:
  - public/data/downloads/westchester-sidewalks-v5.3.geojson.gz
  - public/data/downloads/westchester-sidewalks-v5.3.fgb
  - public/data/downloads/westchester-sidewalks-v5.3.parquet
  - public/data/downloads/README.md (license + manifest)
  - public/data/downloads/manifest.json (machine-readable manifest)
"""
from __future__ import annotations
import gzip
import shutil
import json
from pathlib import Path
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
SRC = PROJECT_ROOT.parent / "TAYLOR_DELIVERABLES_v5.3" / "westchester_sidewalk_v5.3.geojson"
OUT_DIR = PROJECT_ROOT / "Technical/src/webmap/public/data/downloads"
OUT_DIR.mkdir(parents=True, exist_ok=True)

BASE = "westchester-sidewalks-v5.3"


def main() -> None:
    print(f"Loading {SRC}")
    gdf = gpd.read_file(SRC)
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    print(f"  {len(gdf):,} features in EPSG:{gdf.crs.to_epsg()}")

    # 1. gzipped GeoJSON
    gj_path = OUT_DIR / f"{BASE}.geojson"
    gz_path = OUT_DIR / f"{BASE}.geojson.gz"
    gdf.to_file(gj_path, driver="GeoJSON")
    with open(gj_path, "rb") as fin, gzip.open(gz_path, "wb", compresslevel=9) as fout:
        shutil.copyfileobj(fin, fout)
    gj_path.unlink()  # keep only gzipped version
    print(f"  Wrote {gz_path} ({gz_path.stat().st_size / 1024 / 1024:.1f} MB)")

    # 2. FlatGeobuf
    fgb_path = OUT_DIR / f"{BASE}.fgb"
    if fgb_path.exists():
        fgb_path.unlink()
    gdf.to_file(fgb_path, driver="FlatGeobuf")
    print(f"  Wrote {fgb_path} ({fgb_path.stat().st_size / 1024 / 1024:.1f} MB)")

    # 3. GeoParquet
    pq_path = OUT_DIR / f"{BASE}.parquet"
    gdf.to_parquet(pq_path, compression="zstd", geometry_encoding="WKB")
    print(f"  Wrote {pq_path} ({pq_path.stat().st_size / 1024 / 1024:.1f} MB)")

    # 4. README + manifest
    readme = OUT_DIR / "README.md"
    manifest = {
        "as_of": "2025-11-28",
        "version": "v5.3",
        "source_geojson": str(SRC.relative_to(PROJECT_ROOT.parent)).replace("\\", "/"),
        "feature_count": int(len(gdf)),
        "crs": f"EPSG:{gdf.crs.to_epsg()}",
        "license": "ODbL (matching OSM road network source)",
        "files": [
            {"name": f"{BASE}.geojson.gz", "format": "GeoJSON (gzip)", "size_bytes": gz_path.stat().st_size},
            {"name": f"{BASE}.fgb", "format": "FlatGeobuf", "size_bytes": fgb_path.stat().st_size},
            {"name": f"{BASE}.parquet", "format": "GeoParquet (zstd-compressed)", "size_bytes": pq_path.stat().st_size},
        ],
        "attribute_schema": {
            "road_id": "string|int - segment identifier from OSM-derived road network",
            "left_pct": "float - percent of sample points hitting sidewalk to the left",
            "right_pct": "float - percent of sample points hitting sidewalk to the right",
            "has_left": "0|1 - left side covered (>=35% threshold)",
            "has_right": "0|1 - right side covered (>=35% threshold)",
            "coverage_type": "string - one of {none, one_side, both_sides}",
            "road_length_ft": "float - segment length in US feet (EPSG:2260 measurement)",
        },
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    readme.write_text(
        f"""# Westchester Sidewalk Coverage v5.3 - Downloads

## Files

| File | Format | Size | Use case |
|------|--------|------|----------|
| `{BASE}.geojson.gz` | GeoJSON (gzipped) | {gz_path.stat().st_size / 1024 / 1024:.1f} MB | Maximum compatibility (browser, QGIS, ArcGIS) |
| `{BASE}.fgb` | FlatGeobuf | {fgb_path.stat().st_size / 1024 / 1024:.1f} MB | Spatial-indexed binary; supports range queries over HTTP |
| `{BASE}.parquet` | GeoParquet (zstd) | {pq_path.stat().st_size / 1024 / 1024:.1f} MB | Analytics - load with `geopandas.read_parquet()` or DuckDB-spatial |

## Schema

See `manifest.json` for the full attribute dictionary.

## License

ODbL (Open Data Commons Open Database License), matching the upstream OpenStreetMap
road network. You may freely use, modify, and redistribute this data as long as
you (a) attribute the source and (b) keep derivative datasets under ODbL.

## Provenance

Derived from `{SRC.name}` ({len(gdf):,} features) via the buffer-inferred v5.3 methodology
(seg20_buf35, 35% threshold). See the methodology page for the full pipeline.

## Citation

> Westchester Sidewalk Coverage v5.3 (2025). Derived from OSM road network and
> project-internal sidewalk geometry. Methodology: buffer-inferred coverage at
> 20-meter segment length, 35-meter buffer, 35% threshold. Aggregate: 22.8% of
> road-miles have sidewalk on >=1 side. Available under ODbL.

## Refresh cadence

OSM road network: monthly. Sidewalk source layer: episodic. Full export rebuild: annual.
""",
        encoding="utf-8",
    )
    print(f"  Wrote {readme} and manifest.json")


if __name__ == "__main__":
    main()
