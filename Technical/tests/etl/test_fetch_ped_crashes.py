"""Tests for the NHTSA FARS pedestrian-crash ETL.

The core unit test exercises ``clean_coords``, which drops FARS lat/lon
sentinel values (777.7 / 888.8 / 999.9 and out-of-range coordinates) and
keeps valid Westchester County coordinates (~41.0 N, ~-73.8 W).

An optional live smoke test hits the public FARS CrashAPI. As of 2026-05-28
the host ``crashviewer.nhtsa.dot.gov`` returns HTTP 403 (Akamai edge block)
from this environment, so the smoke test skips on any network/HTTP failure
rather than failing the suite.
"""
from __future__ import annotations

import pytest


def test_clean_coords_drops_lat_sentinels():
    from src.etl.fetch_ped_crashes import clean_coords

    # FARS sentinel latitudes for unknown/not-applicable.
    assert clean_coords(77.7777, -73.8) is None
    assert clean_coords(88.8888, -73.8) is None
    assert clean_coords(99.9999, -73.8) is None


def test_clean_coords_drops_lon_sentinels():
    from src.etl.fetch_ped_crashes import clean_coords

    # FARS sentinel longitudes (stored as positive magnitudes in the API).
    assert clean_coords(41.0, 777.7777) is None
    assert clean_coords(41.0, 888.8888) is None
    assert clean_coords(41.0, 999.9999) is None


def test_clean_coords_drops_out_of_range():
    from src.etl.fetch_ped_crashes import clean_coords

    assert clean_coords(None, -73.8) is None
    assert clean_coords(41.0, None) is None
    assert clean_coords(0.0, 0.0) is None  # null island
    assert clean_coords(95.0, -73.8) is None  # lat > 90
    assert clean_coords(41.0, 200.0) is None  # lon out of range
    assert clean_coords(41.0, 0.0) is None  # zero lon in a place that is not 0


def test_clean_coords_keeps_valid_westchester():
    from src.etl.fetch_ped_crashes import clean_coords

    # FARS reports longitude as a positive magnitude (west); we normalise to
    # a signed value, so both -73.8 and 73.8 must map to the same negative lon.
    lat, lon = clean_coords(41.0339, -73.7629)
    assert lat == pytest.approx(41.0339)
    assert lon == pytest.approx(-73.7629)

    lat2, lon2 = clean_coords(41.0339, 73.7629)
    assert lat2 == pytest.approx(41.0339)
    assert lon2 == pytest.approx(-73.7629)


def test_clean_coords_accepts_string_inputs():
    from src.etl.fetch_ped_crashes import clean_coords

    lat, lon = clean_coords("41.0339", "-73.7629")
    assert lat == pytest.approx(41.0339)
    assert lon == pytest.approx(-73.7629)
    assert clean_coords("777.7777", "-73.8") is None


@pytest.mark.smoke
def test_fars_live_smoke():
    """Live smoke: pull one FARS year for Westchester.

    Skips (does not fail) when the FARS host is unreachable or returns a
    non-2xx status, which is the current state of this environment (403).
    """
    import requests

    from src.etl.fetch_ped_crashes import fetch_year

    try:
        rows = fetch_year(2021)
    except requests.RequestException as exc:
        pytest.skip(f"FARS API unreachable: {exc}")
    except RuntimeError as exc:
        pytest.skip(f"FARS API returned non-JSON / blocked: {exc}")

    # If we got here the API answered; rows is a list of dicts (may be empty).
    assert isinstance(rows, list)
    for r in rows:
        assert isinstance(r, dict)
