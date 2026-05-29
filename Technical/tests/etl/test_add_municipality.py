"""Tests for municipality spatial-join onto v6 segments."""
from __future__ import annotations

import geopandas as gpd
from shapely.geometry import LineString, box

from src.etl.add_municipality import join_municipality


def _segments():
    # Two short roads in EPSG:2260 (US ft). The join reprojects internally, but
    # 2260 in == 2260 work CRS, so geometry is preserved.
    return gpd.GeoDataFrame(
        {"road_id": [1, 2], "functional_class": ["residential", "tertiary"]},
        geometry=[LineString([(0, 0), (10, 0)]), LineString([(500, 500), (510, 500)])],
        crs="EPSG:2260",
    )


def _munis():
    return gpd.GeoDataFrame(
        {"name": ["Alpha"]},
        geometry=[box(-50, -50, 100, 100)],
        crs="EPSG:2260",
    )


def test_segment_inside_polygon_gets_name():
    out = join_municipality(_segments(), _munis())
    assert out.loc[0, "municipality"] == "Alpha"


def test_segment_outside_all_polygons_is_null():
    out = join_municipality(_segments(), _munis())
    assert out.loc[1, "municipality"] is None or (out["municipality"].isna()[1])


def test_row_count_and_columns_preserved():
    segs = _segments()
    out = join_municipality(segs, _munis())
    assert len(out) == len(segs)
    assert "municipality" in out.columns
    # original columns intact
    for c in ("road_id", "functional_class", "geometry"):
        assert c in out.columns
