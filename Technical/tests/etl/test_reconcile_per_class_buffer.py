"""Tests for v6 sidewalk coverage (authoritative polygons + per-class buffer)."""
from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import LineString, box

from src.etl import reconcile_per_class_buffer as rc


# --- buffer width by functional class -------------------------------------

def test_buffer_residential():
    assert rc.buffer_ft_for_class("residential") == pytest.approx(49.2, abs=0.5)


def test_buffer_local():
    assert rc.buffer_ft_for_class("living_street") == pytest.approx(49.2, abs=0.5)


def test_buffer_collector_tertiary():
    assert rc.buffer_ft_for_class("tertiary") == pytest.approx(82.0, abs=0.5)
    assert rc.buffer_ft_for_class("collector") == pytest.approx(82.0, abs=0.5)


def test_buffer_arterial():
    assert rc.buffer_ft_for_class("motorway") == pytest.approx(114.8, abs=0.5)
    assert rc.buffer_ft_for_class("primary") == pytest.approx(114.8, abs=0.5)
    assert rc.buffer_ft_for_class("secondary") == pytest.approx(114.8, abs=0.5)


def test_buffer_unknown_falls_back_to_25m():
    assert rc.buffer_ft_for_class("unknown") == pytest.approx(82.0, abs=0.5)
    assert rc.buffer_ft_for_class(None) == pytest.approx(82.0, abs=0.5)


# --- OSM highway -> buffer tier mapping -----------------------------------

def test_tier_arterial_classes():
    for hw in ("motorway", "motorway_link", "trunk", "trunk_link",
               "primary", "primary_link", "secondary", "secondary_link"):
        assert rc.osm_highway_to_tier(hw) == "arterial"
        assert rc.buffer_ft_for_class(hw) == pytest.approx(114.8, abs=0.5)


def test_tier_collector_classes():
    for hw in ("tertiary", "tertiary_link", "unclassified"):
        assert rc.osm_highway_to_tier(hw) == "collector"
        assert rc.buffer_ft_for_class(hw) == pytest.approx(82.0, abs=0.5)


def test_tier_local_classes():
    for hw in ("residential", "living_street", "road"):
        assert rc.osm_highway_to_tier(hw) == "local"
        assert rc.buffer_ft_for_class(hw) == pytest.approx(49.2, abs=0.5)


def test_tier_unknown_falls_back():
    assert rc.osm_highway_to_tier("banana") == "fallback"
    assert rc.osm_highway_to_tier(None) == "fallback"
    assert rc.buffer_ft_for_class("banana") == pytest.approx(82.0, abs=0.5)


# --- coverage type derivation ---------------------------------------------

def test_derive_coverage_type():
    assert rc.derive_coverage_type(0) == "none"
    assert rc.derive_coverage_type(1) == "one_side"
    assert rc.derive_coverage_type(2) == "both_sides"


# --- synthetic adjacency fixture ------------------------------------------

def test_one_side_adjacency_synthetic():
    """A short E-W road with a sidewalk polygon only on its NORTH side.

    Built in a projected CRS (EPSG:2260, US feet) so distances are real feet.
    The road runs along y=0 from x=0..100 ft. The sidewalk polygon sits ~10 ft
    north of the line. With a 49.2 ft per-side buffer, only the north side
    should register coverage -> n_sides_covered == 1 -> 'one_side'.
    """
    road = LineString([(0, 0), (100, 0)])
    roads = gpd.GeoDataFrame(
        {"road_id": [1], "functional_class": ["residential"]},
        geometry=[road],
        crs="EPSG:2260",
    )
    # polygon hugging the north side of the road
    north_poly = box(0, 5, 100, 15)
    auth = gpd.GeoDataFrame(geometry=[north_poly], crs="EPSG:2260")

    res = rc.compute_coverage(roads, auth, osm_lines=None)
    row = res.iloc[0]
    assert int(row["n_sides_covered"]) == 1
    assert row["coverage_type"] == "one_side"
    assert row["source_tier"] == "authoritative"
    assert row["confidence"] == "high"


def test_both_sides_adjacency_synthetic():
    road = LineString([(0, 0), (100, 0)])
    roads = gpd.GeoDataFrame(
        {"road_id": [1], "functional_class": ["residential"]},
        geometry=[road],
        crs="EPSG:2260",
    )
    north_poly = box(0, 5, 100, 15)
    south_poly = box(0, -15, 100, -5)
    auth = gpd.GeoDataFrame(geometry=[north_poly, south_poly], crs="EPSG:2260")

    res = rc.compute_coverage(roads, auth, osm_lines=None)
    row = res.iloc[0]
    assert int(row["n_sides_covered"]) == 2
    assert row["coverage_type"] == "both_sides"


def test_no_coverage_synthetic():
    road = LineString([(0, 0), (100, 0)])
    roads = gpd.GeoDataFrame(
        {"road_id": [1], "functional_class": ["residential"]},
        geometry=[road],
        crs="EPSG:2260",
    )
    # polygon far away (>49.2 ft) on neither side's buffer
    far_poly = box(0, 500, 100, 510)
    auth = gpd.GeoDataFrame(geometry=[far_poly], crs="EPSG:2260")

    res = rc.compute_coverage(roads, auth, osm_lines=None)
    row = res.iloc[0]
    assert int(row["n_sides_covered"]) == 0
    assert row["coverage_type"] == "none"
    assert row["source_tier"] == "none"
    assert row["confidence"] == "none"


def test_osm_supplements_when_authoritative_absent():
    """No authoritative polygon, but an OSM footway on the north side."""
    road = LineString([(0, 0), (100, 0)])
    roads = gpd.GeoDataFrame(
        {"road_id": [1], "functional_class": ["residential"]},
        geometry=[road],
        crs="EPSG:2260",
    )
    auth = gpd.GeoDataFrame(geometry=[], crs="EPSG:2260")
    osm = gpd.GeoDataFrame(geometry=[LineString([(0, 10), (100, 10)])], crs="EPSG:2260")

    res = rc.compute_coverage(roads, auth, osm_lines=osm)
    row = res.iloc[0]
    assert int(row["n_sides_covered"]) == 1
    assert row["coverage_type"] == "one_side"
    assert row["source_tier"] == "osm"
    assert row["confidence"] == "medium"
