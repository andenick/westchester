"""Tests for the stratified validation-sample builder."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString

from src.etl.build_validation_sample import allocate, build_sample, streetview_url


def test_allocate_floor_and_total():
    sizes = pd.Series({"a": 100, "b": 100, "c": 8, "d": 2})
    alloc = allocate(sizes, n_total=50, floor=5)
    assert int(alloc.sum()) == 50
    # small strata get at least min(floor, size)
    assert alloc["c"] >= 5
    assert alloc["d"] == 2  # capped at stratum size
    # never exceed stratum size
    assert (alloc <= sizes).all()


def test_allocate_handles_n_larger_than_pop():
    sizes = pd.Series({"a": 3, "b": 4})
    alloc = allocate(sizes, n_total=400, floor=5)
    assert (alloc <= sizes).all()


def test_streetview_url_format():
    url = streetview_url(41.0, -73.5)
    assert "map_action=pano" in url
    assert "viewpoint=41.000000,-73.500000" in url


def _synthetic_gdf(n=300, seed=0):
    rng = np.random.default_rng(seed)
    classes = rng.choice(["residential", "tertiary", "primary"], size=n)
    covers = rng.choice(["none", "one_side", "both_sides"], size=n)
    geoms = [LineString([(x, 0), (x + 5, 0)]) for x in range(n)]
    return gpd.GeoDataFrame(
        {
            "road_id": range(n),
            "functional_class": classes,
            "coverage_type": covers,
            "source_tier": rng.choice(["authoritative", "osm", "none"], size=n),
            "confidence": rng.choice(["high", "medium", "none"], size=n),
            "municipality": "Testville",
        },
        geometry=geoms,
        crs="EPSG:2260",
    )


def test_build_sample_size_and_reproducible():
    gdf = _synthetic_gdf()
    s1 = build_sample(gdf, n_total=100, floor=5, seed=42)
    s2 = build_sample(gdf, n_total=100, floor=5, seed=42)
    assert len(s1) == 100
    assert s1.equals(s2)  # deterministic
    assert {"centroid_lat", "centroid_lon", "streetview_url", "verified_coverage"} <= set(s1.columns)
    assert (s1["verified_coverage"] == "").all()
