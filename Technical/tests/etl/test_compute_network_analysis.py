"""Tests for the network-analysis ETL (Phase 4 / Task 4.A).

Synthetic-fixture unit tests for the pure graph/geometry helpers — no big data,
no network access, no tippecanoe. They exercise the load-bearing logic:

  * ``build_graph_from_lines`` + ``compute_islands`` — three segments forming an
    "L" plus one disconnected segment must yield exactly two connected
    components, with per-island lengths computed correctly.
  * ``gap_rate_in_buffer`` — given segments with known lengths + coverage_type
    inside a buffer, the gap rate is gap-feet / total-feet.
  * ``sidewalk_score`` — area ratio of two reachable-node hulls is in [0, 1].

Run:
    pytest Technical/tests/etl/test_compute_network_analysis.py -v
"""
from __future__ import annotations

import math

import pytest
from shapely.geometry import LineString, Point


# --- graph builder + islands -------------------------------------------------

def test_two_islands_from_L_plus_disconnected():
    """Three segments forming an L (sharing endpoints) are one island; a fourth
    segment far away is a second island. Lengths are summed per island.

    Coordinates are in a flat planar CRS (feet) so lengths are exact:
      A: (0,0)-(100,0)      len 100
      B: (100,0)-(100,100)  len 100   (shares node with A at (100,0))
      C: (100,100)-(200,100)len 100   (shares node with B at (100,100))
      D: (1000,1000)-(1000,1300) len 300  (disconnected)
    Island 1 = A+B+C = 300 ft; island 2 = D = 300 ft.
    """
    from src.etl.compute_network_analysis import build_graph_from_lines, compute_islands

    lines = [
        LineString([(0, 0), (100, 0)]),
        LineString([(100, 0), (100, 100)]),
        LineString([(100, 100), (200, 100)]),
        LineString([(1000, 1000), (1000, 1300)]),
    ]
    g = build_graph_from_lines(lines, snap_tol=1.0)
    edge_island, island_len = compute_islands(g)

    # exactly two islands
    assert len(island_len) == 2
    # each edge got an island id
    assert len(edge_island) == 4
    # the three connected edges share one island, the fourth is alone
    ids = list(edge_island.values())
    from collections import Counter
    counts = sorted(Counter(ids).values())
    assert counts == [1, 3]
    # lengths: one island 300, other 300
    lens = sorted(round(v, 3) for v in island_len.values())
    assert lens == [300.0, 300.0]


def test_snap_tolerance_merges_near_endpoints():
    """Endpoints within the snap tolerance are treated as the same node, so two
    segments that *almost* touch still form a single connected island."""
    from src.etl.compute_network_analysis import build_graph_from_lines, compute_islands

    lines = [
        LineString([(0, 0), (100, 0)]),
        LineString([(100.5, 0), (200, 0)]),  # 0.5 ft gap
    ]
    g = build_graph_from_lines(lines, snap_tol=2.0)
    edge_island, island_len = compute_islands(g)
    assert len(island_len) == 1  # merged into one island


def test_no_snap_leaves_gap_as_two_islands():
    """With a tolerance smaller than the gap, the same two segments stay split."""
    from src.etl.compute_network_analysis import build_graph_from_lines, compute_islands

    lines = [
        LineString([(0, 0), (100, 0)]),
        LineString([(100.5, 0), (200, 0)]),
    ]
    g = build_graph_from_lines(lines, snap_tol=0.1)
    _, island_len = compute_islands(g)
    assert len(island_len) == 2


# --- gap_rate_in_buffer ------------------------------------------------------

def test_gap_rate_basic():
    """Two 'none' segments (100+200) and two covered (300+400): gap-feet 300 of
    total 1000 -> 0.30."""
    from src.etl.compute_network_analysis import gap_rate_in_buffer

    lengths = [100.0, 200.0, 300.0, 400.0]
    coverage = ["none", "none", "one_side", "both_sides"]
    rate = gap_rate_in_buffer(lengths, coverage)
    assert rate == pytest.approx(0.30)


def test_gap_rate_all_none_is_one():
    from src.etl.compute_network_analysis import gap_rate_in_buffer

    assert gap_rate_in_buffer([50.0, 50.0], ["none", "none"]) == pytest.approx(1.0)


def test_gap_rate_all_covered_is_zero():
    from src.etl.compute_network_analysis import gap_rate_in_buffer

    assert gap_rate_in_buffer([50.0, 50.0], ["one_side", "both_sides"]) == pytest.approx(0.0)


def test_gap_rate_empty_is_none():
    """No segments in the buffer -> undefined (None), not a divide-by-zero."""
    from src.etl.compute_network_analysis import gap_rate_in_buffer

    assert gap_rate_in_buffer([], []) is None


# --- sidewalk_score ----------------------------------------------------------

def test_sidewalk_score_in_unit_interval():
    """A toy 2-graph case: the sidewalk reachable hull is a sub-region of the
    street reachable hull, so the score is in [0, 1] and < 1."""
    from src.etl.compute_network_analysis import sidewalk_score

    # street walkshed nodes: a 200x200 square (area 40000)
    street_nodes = [(0, 0), (200, 0), (200, 200), (0, 200)]
    # sidewalk walkshed nodes: a 100x100 square (area 10000)
    sidewalk_nodes = [(0, 0), (100, 0), (100, 100), (0, 100)]
    score = sidewalk_score(sidewalk_nodes, street_nodes)
    assert 0.0 <= score <= 1.0
    assert score == pytest.approx(10000.0 / 40000.0, rel=1e-6)


def test_sidewalk_score_equal_hulls_is_one():
    from src.etl.compute_network_analysis import sidewalk_score

    nodes = [(0, 0), (100, 0), (100, 100), (0, 100)]
    assert sidewalk_score(nodes, nodes) == pytest.approx(1.0)


def test_sidewalk_score_no_street_area_is_none():
    """Degenerate street hull (collinear / <3 points) -> undefined score."""
    from src.etl.compute_network_analysis import sidewalk_score

    assert sidewalk_score([(0, 0), (1, 0)], [(0, 0), (1, 0)]) is None


# --- snap_point_to_graph -----------------------------------------------------

def test_snap_point_to_nearest_node():
    """A query point snaps to the closest graph node."""
    from src.etl.compute_network_analysis import build_graph_from_lines, snap_point_to_graph

    lines = [LineString([(0, 0), (100, 0)]), LineString([(100, 0), (100, 100)])]
    g = build_graph_from_lines(lines, snap_tol=1.0)
    node = snap_point_to_graph(g, Point(102, 3))  # nearest is (100, 0)
    assert node is not None
    assert math.isclose(node[0], 100, abs_tol=2)
    assert math.isclose(node[1], 0, abs_tol=2)
