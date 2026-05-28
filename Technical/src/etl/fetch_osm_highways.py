#!/usr/bin/env python3
"""Pull the complete OSM highway network for Westchester (functional-class source).

This complements ``fetch_osm_sidewalks.py``: rather than only the sidewalk-tagged
ways, this pulls EVERY vehicular ``way[highway]`` in the Westchester bbox. The
v6 reconciliation nearest-joins road segments against this network to assign a
functional class (local / collector / arterial) to the large majority of
segments, so the per-class buffer methodology is actually exercised.

Footways / paths / cycleways / steps / pedestrian / track / service /
construction / proposed are excluded -- we want the vehicular road network.

Scope: bounding box around Westchester County, NY
  (south, west, north, east) = (40.88, -73.99, 41.37, -73.48).

Acquired: 2026-05-28 from overpass-api.de
Writes: Technical/data/processed/osm_highways.parquet  (LineStrings, EPSG:4326)
Columns: osm_id, highway, name, geometry

Usage:
    python -m src.etl.fetch_osm_highways
"""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import requests
from shapely.geometry import LineString

# File lives at Westchester/Technical/src/etl/fetch_osm_highways.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUT = PROJECT_ROOT / "Technical" / "data" / "processed" / "osm_highways.parquet"

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# A descriptive User-Agent is required; the requests default UA gets a 406 from
# the public Overpass endpoint.
HEADERS = {
    "User-Agent": "Westchester-Sidewalks-ETL/1.0 (research; contact via project repo)"
}
BBOX = (40.88, -73.99, 41.37, -73.48)  # south, west, north, east

# Exclude footways/paths/cycleways -- we want the VEHICULAR road network for class.
QUERY = f"""
[out:json][timeout:240];
(
  way["highway"]["highway"!~"footway|path|cycleway|steps|pedestrian|track|service|construction|proposed"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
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


def fetch_highways() -> gpd.GeoDataFrame:
    """Fetch the complete OSM highway network for Westchester (EPSG:4326)."""
    elements = _query_overpass().get("elements", [])
    records = []
    for el in elements:
        geom = el.get("geometry")
        if not geom or len(geom) < 2:
            continue
        tags = el.get("tags", {})
        records.append({
            "osm_id": el.get("id"),
            "highway": tags.get("highway"),
            "name": tags.get("name"),
            "geometry": LineString([(pt["lon"], pt["lat"]) for pt in geom]),
        })
    return gpd.GeoDataFrame(records, crs="EPSG:4326")


def main() -> None:
    gdf = fetch_highways()
    print(f"  {len(gdf):,} highway ways")
    if len(gdf):
        print(gdf["highway"].value_counts().to_string())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(OUT, compression="zstd")
    print(f"  Wrote {OUT} ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
