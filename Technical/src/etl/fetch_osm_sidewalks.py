#!/usr/bin/env python3
"""Pull OSM sidewalk information for Westchester County via Overpass.

Two distinct OSM sidewalk representations are captured:
  1. sidewalk[:left|:right]=* tags on highway centerlines (sidewalk attached to
     the road geometry, e.g. sidewalk=both / left / right / no).
  2. highway=footway + footway=sidewalk standalone sidewalk ways (sidewalk
     mapped as its own line, independent of any road centerline).

Scope: bounding box around Westchester County, NY
  (south, west, north, east) = (40.88, -73.99, 41.37, -73.48).
A bbox is used rather than the admin_level=6 area to avoid area-resolution
flakiness on the public endpoint.

Acquired: 2026-05-28 from overpass-api.de
Writes: Technical/data/processed/sidewalk_osm_tags.parquet (EPSG:4326)

Usage:
    python -m src.etl.fetch_osm_sidewalks
"""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import requests
from shapely.geometry import LineString

# Repo paths. File lives at Westchester/Technical/src/etl/fetch_osm_sidewalks.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]  # .../Westchester
OUT = PROJECT_ROOT / "Technical" / "data" / "processed" / "sidewalk_osm_tags.parquet"

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# A descriptive User-Agent is required; the requests default UA gets a 406 from
# the public Overpass endpoint.
HEADERS = {
    "User-Agent": "Westchester-Sidewalks-ETL/1.0 (research; contact via project repo)"
}
BBOX = (40.88, -73.99, 41.37, -73.48)  # south, west, north, east

QUERY = f"""
[out:json][timeout:180];
(
  way["highway"]["sidewalk"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["highway"]["sidewalk:left"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["highway"]["sidewalk:right"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["highway"="footway"]["footway"="sidewalk"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
);
out geom tags;
"""


def _query_overpass() -> dict:
    """POST the Overpass query, with a single 30s backoff on transient failure.

    Be polite: one query, generous timeout, at most one retry. Overpass returns
    429 (too many requests) / 504 (gateway timeout) when busy.
    """
    try:
        r = requests.post(
            OVERPASS_URL, data={"data": QUERY}, headers=HEADERS, timeout=300
        )
        if r.status_code in (429, 504):
            raise requests.HTTPError(f"transient Overpass status {r.status_code}")
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as exc:
        print(f"  Overpass attempt 1 failed ({exc}); backing off 30s and retrying once...")
        time.sleep(30)
        r = requests.post(
            OVERPASS_URL, data={"data": QUERY}, headers=HEADERS, timeout=300
        )
        r.raise_for_status()
        return r.json()


def fetch_osm() -> gpd.GeoDataFrame:
    """Fetch OSM sidewalk ways for Westchester as an EPSG:4326 GeoDataFrame."""
    elements = _query_overpass().get("elements", [])
    records = []
    for el in elements:
        geom = el.get("geometry")
        if not geom or len(geom) < 2:
            continue
        line = LineString([(pt["lon"], pt["lat"]) for pt in geom])
        tags = el.get("tags", {})
        records.append({
            "osm_id": el.get("id"),
            "highway": tags.get("highway"),
            "sidewalk": tags.get("sidewalk"),
            "sidewalk_left": tags.get("sidewalk:left"),
            "sidewalk_right": tags.get("sidewalk:right"),
            "footway": tags.get("footway"),
            "is_standalone": tags.get("highway") == "footway"
            and tags.get("footway") == "sidewalk",
            "geometry": line,
        })
    gdf = gpd.GeoDataFrame(records, crs="EPSG:4326")
    return gdf


def main() -> None:
    gdf = fetch_osm()
    print(f"  {len(gdf):,} OSM sidewalk-related ways")
    if len(gdf):
        print(f"    standalone footway=sidewalk: {int(gdf['is_standalone'].sum())}")
        print(f"    tagged centerlines: {int((~gdf['is_standalone']).sum())}")
    gdf["source_tier"] = "osm_tagged"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(OUT, compression="zstd")
    print(f"  Wrote {OUT} ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
