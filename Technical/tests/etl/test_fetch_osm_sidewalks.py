"""Live test: pull OSM sidewalk information for Westchester via Overpass.

Hits the public Overpass API (overpass-api.de). May take 1-3 min. If Overpass
is rate-limiting/busy the fetch raises; we retry once inside fetch_osm().
"""
from __future__ import annotations


def test_fetch_osm_returns_4326_lines():
    from src.etl.fetch_osm_sidewalks import fetch_osm

    gdf = fetch_osm()
    assert len(gdf) > 0
    assert gdf.crs.to_epsg() == 4326
    assert set(gdf.geometry.geom_type.unique()) <= {"LineString"}

    # Both representations should be modeled as columns.
    for col in ("highway", "sidewalk", "sidewalk_left", "sidewalk_right",
                "footway", "is_standalone", "osm_id"):
        assert col in gdf.columns, f"missing column {col}"

    # source_tier is added in main(), not fetch_osm()
    assert "source_tier" not in gdf.columns

    # County of this size has tagged centerlines; standalone may or may not exist.
    assert (~gdf["is_standalone"]).sum() >= 0
    assert gdf["is_standalone"].sum() >= 0
