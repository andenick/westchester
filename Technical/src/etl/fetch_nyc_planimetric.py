"""Pull NYC Planimetric Sidewalk polygons along the Westchester-NYC (Bronx) border.

Dataset: NYC Open Data Planimetric Database: Sidewalk, +-1.25 ft accuracy.
The public landing page (vfx9-tbb6) is a map-visualization view that exposes no
SODA-queryable geometry; its backing tabular dataset is 52n9-sdep, which carries
the multipolygon `the_geom` column. We query the backing resource directly.

Context layer only -- labeled 'outside Westchester' in the UI. The southern
Westchester municipalities (Yonkers, Mount Vernon, Pelham) abut the Bronx, so
NYC's gold-standard planimetric sidewalks give users continuity at the border.

Acquired: 2026-05-28
Writes: Technical/data/processed/sidewalk_nyc_border.parquet (EPSG:4326)

Usage:
    python -m src.etl.fetch_nyc_planimetric
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import geopandas as gpd
import requests

# File lives at Westchester/Technical/src/etl/fetch_nyc_planimetric.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]  # .../Westchester
OUT = PROJECT_ROOT / "Technical" / "data" / "processed" / "sidewalk_nyc_border.parquet"

# vfx9-tbb6 is a map view with no SODA geometry; 52n9-sdep is its backing dataset.
SODA_GEOJSON = "https://data.cityofnewyork.us/resource/52n9-sdep.geojson"
# Bronx-Westchester border strip
BBOX = {"top": 40.92, "left": -73.93, "bottom": 40.88, "right": -73.78}
GEOM_COL = "the_geom"  # multipolygon column on 52n9-sdep


def pull_border(geom_col: str = GEOM_COL, limit: int = 50000) -> gpd.GeoDataFrame:
    """Fetch NYC planimetric sidewalk polygons inside the Bronx border bbox.

    Socrata `within_box(geom, top_lat, left_lon, bottom_lat, right_lon)`.
    Returns a GeoDataFrame in EPSG:4326.
    """
    where = (
        f"within_box({geom_col}, {BBOX['top']}, {BBOX['left']}, "
        f"{BBOX['bottom']}, {BBOX['right']})"
    )
    params = {"$where": where, "$limit": limit}
    r = requests.get(SODA_GEOJSON, params=params, timeout=180)
    r.raise_for_status()
    gdf = gpd.read_file(BytesIO(r.content))
    if len(gdf) and (gdf.crs is None):
        gdf = gdf.set_crs(4326)
    elif len(gdf) and gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    return gdf


def main() -> None:
    gdf = pull_border()
    print(f"  {len(gdf):,} NYC sidewalk polygons in border strip")
    gdf["source_tier"] = "nyc_planimetric"
    gdf["context_only"] = True  # outside Westchester -- display as muted/labeled context
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(OUT, compression="zstd")
    print(f"  Wrote {OUT} ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
