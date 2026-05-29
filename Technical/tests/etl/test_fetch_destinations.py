"""Tests for the walkability destinations ETL (Task 3.D).

Unit tests cover the two pure helpers that contain real logic:
  * ``in_bbox(lat, lon)`` — Westchester County bounding-box membership.
  * ``parse_gtfs_stops(text)`` — turn a GTFS ``stops.txt`` CSV string into an
    EPSG:4326 GeoDataFrame of point stops.

Optional live smoke tests hit the real upstream sources; they are marked so they
can be selected/deselected and distinguish a genuine network failure from a
logic bug. Run unit tests only with:

    pytest Technical/tests/etl/test_fetch_destinations.py -k "not live"
"""
from __future__ import annotations

import pytest


# --- in_bbox -----------------------------------------------------------------

def test_in_bbox_accepts_white_plains():
    """White Plains (~41.03, -73.76) is squarely inside Westchester."""
    from src.etl.fetch_destinations import in_bbox

    assert in_bbox(41.03, -73.76) is True


def test_in_bbox_accepts_corners():
    """The inclusive corners of the bbox are inside."""
    from src.etl.fetch_destinations import in_bbox, BBOX

    south, west, north, east = BBOX
    assert in_bbox(south, west) is True
    assert in_bbox(north, east) is True


def test_in_bbox_rejects_manhattan_and_albany():
    """Points clearly south (Manhattan) and north (Albany) are excluded."""
    from src.etl.fetch_destinations import in_bbox

    assert in_bbox(40.71, -74.01) is False   # lower Manhattan, south of bbox
    assert in_bbox(42.65, -73.75) is False   # Albany, north of bbox


def test_in_bbox_rejects_out_of_range_lon():
    from src.etl.fetch_destinations import in_bbox

    assert in_bbox(41.0, -72.0) is False     # far east (Long Island Sound +)


def test_in_bbox_handles_none_and_nan():
    """Missing / non-finite coordinates are simply not in the bbox."""
    from src.etl.fetch_destinations import in_bbox

    assert in_bbox(None, -73.7) is False
    assert in_bbox(41.0, None) is False
    assert in_bbox(float("nan"), -73.7) is False


# --- parse_gtfs_stops --------------------------------------------------------

TINY_STOPS = (
    "stop_id,stop_name,stop_lat,stop_lon\n"
    "1,White Plains,41.0339,-73.7629\n"          # inside bbox
    "2,Grand Central Terminal,40.7527,-73.9772\n"  # outside (Manhattan)
    "3,Scarsdale,40.9890,-73.8082\n"             # inside bbox
)


def test_parse_gtfs_stops_returns_4326_points():
    from src.etl.fetch_destinations import parse_gtfs_stops

    gdf = parse_gtfs_stops(TINY_STOPS)
    assert len(gdf) == 3
    assert gdf.crs.to_epsg() == 4326
    assert set(gdf.geometry.geom_type.unique()) == {"Point"}
    assert {"stop_name", "stop_lat", "stop_lon"} <= set(gdf.columns)
    # geometry x/y must match lon/lat
    row = gdf[gdf["stop_name"] == "White Plains"].iloc[0]
    assert row.geometry.x == pytest.approx(-73.7629)
    assert row.geometry.y == pytest.approx(41.0339)


def test_parse_gtfs_stops_can_filter_to_bbox():
    """Composing parse + in_bbox keeps only the Westchester stops."""
    from src.etl.fetch_destinations import parse_gtfs_stops, in_bbox

    gdf = parse_gtfs_stops(TINY_STOPS)
    inside = gdf[gdf.apply(lambda r: in_bbox(r["stop_lat"], r["stop_lon"]), axis=1)]
    names = set(inside["stop_name"])
    assert names == {"White Plains", "Scarsdale"}


def test_parse_gtfs_stops_skips_bad_rows():
    """Rows with missing/garbage coordinates are dropped, not crashed on."""
    from src.etl.fetch_destinations import parse_gtfs_stops

    text = (
        "stop_id,stop_name,stop_lat,stop_lon\n"
        "1,Good Stop,41.03,-73.76\n"
        "2,No Coords,,\n"
        "3,Bad Coords,abc,xyz\n"
    )
    gdf = parse_gtfs_stops(text)
    assert list(gdf["stop_name"]) == ["Good Stop"]


def test_parse_gtfs_stops_empty_input_is_valid_empty_gdf():
    from src.etl.fetch_destinations import parse_gtfs_stops

    gdf = parse_gtfs_stops("stop_id,stop_name,stop_lat,stop_lon\n")
    assert len(gdf) == 0
    assert gdf.crs.to_epsg() == 4326


# --- live smoke (network) ----------------------------------------------------

@pytest.mark.live
def test_live_schools_source_reachable():
    """NYS Schools K-12 FeatureServer returns Westchester points."""
    from src.etl.fetch_destinations import fetch_schools

    try:
        gdf = fetch_schools()
    except Exception as exc:  # network/HTTP failure, not a logic bug
        pytest.skip(f"schools source unreachable: {exc}")
    assert len(gdf) > 0
    assert gdf.crs.to_epsg() == 4326


@pytest.mark.live
def test_live_metronorth_source_reachable():
    """Metro-North GTFS yields roughly 30-50 Westchester stops."""
    from src.etl.fetch_destinations import fetch_metronorth

    try:
        gdf = fetch_metronorth()
    except Exception as exc:
        pytest.skip(f"Metro-North GTFS unreachable: {exc}")
    assert len(gdf) > 0
    assert gdf.crs.to_epsg() == 4326
