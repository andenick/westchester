"""Live test: pull the complete OSM highway network for Westchester via Overpass.

Hits the public Overpass API (overpass-api.de). May take 1-3 min. If Overpass
is rate-limiting/busy the fetch raises; we retry once inside fetch_highways().
"""
from __future__ import annotations


def test_fetch_highways_returns_4326_lines():
    from src.etl.fetch_osm_highways import fetch_highways

    gdf = fetch_highways()
    # The vehicular road network of a whole county is well over 1000 ways.
    assert len(gdf) > 1000
    assert gdf.crs.to_epsg() == 4326
    assert set(gdf.geometry.geom_type.unique()) <= {"LineString"}

    for col in ("osm_id", "highway", "name", "geometry"):
        assert col in gdf.columns, f"missing column {col}"

    # highway must be populated (it is the functional-class source).
    assert gdf["highway"].notna().all()
    # We excluded footway/path/cycleway etc. -> none of those should appear.
    excluded = {"footway", "path", "cycleway", "steps", "pedestrian",
                "track", "service", "construction", "proposed"}
    assert excluded.isdisjoint(set(gdf["highway"].unique()))
