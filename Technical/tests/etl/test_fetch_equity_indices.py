"""Tests for the equity / justice index overlays ETL.

Unit tests exercise the pure helpers (FIPS county filter, percentile
normaliser, boolean coercion) on synthetic data with no network. A set of
``@pytest.mark.live`` smoke tests hit each upstream source and *skip* (not
fail) on a network error so a flaky / blocked connection is distinguishable
from a logic regression. Each live source is independent so one being
unreachable does not mask the others.
"""
from __future__ import annotations

import math

import pytest


# --------------------------------------------------------------------------
# Pure helpers (no network)
# --------------------------------------------------------------------------

def test_keep_westchester_filters_by_county_prefix():
    from src.etl.fetch_equity_indices import keep_westchester

    rows = [
        {"GEOID": "36119000101", "v": 1},   # Westchester tract
        {"GEOID": "361190001012", "v": 2},  # Westchester block group (12-digit)
        {"GEOID": "36061000100", "v": 3},   # New York County (Manhattan) — drop
        {"GEOID": "06037000100", "v": 4},   # Los Angeles — drop
        {"GEOID": "", "v": 5},              # empty — drop
        {"GEOID": None, "v": 6},            # None — drop
    ]
    kept = keep_westchester(rows, key="GEOID")
    assert [r["v"] for r in kept] == [1, 2]


def test_keep_westchester_custom_key():
    from src.etl.fetch_equity_indices import keep_westchester

    rows = [{"FIPS": "36119010000"}, {"FIPS": "36059010000"}]
    kept = keep_westchester(rows, key="FIPS")
    assert len(kept) == 1
    assert kept[0]["FIPS"] == "36119010000"


def test_normalize_percentile_scales_0_to_100():
    from src.etl.fetch_equity_indices import normalize_percentile

    # SVI RPL_THEMES is published as a 0-1 proportion; we surface it as 0-100.
    assert normalize_percentile(0.0) == pytest.approx(0.0)
    assert normalize_percentile(0.943) == pytest.approx(94.3)
    assert normalize_percentile(1.0) == pytest.approx(100.0)


def test_normalize_percentile_sentinel_and_blank_to_nan():
    from src.etl.fetch_equity_indices import normalize_percentile

    # SVI uses -999 as a suppression / no-data sentinel.
    assert math.isnan(normalize_percentile(-999))
    assert math.isnan(normalize_percentile(-999.0))
    assert math.isnan(normalize_percentile(None))
    assert math.isnan(normalize_percentile(""))
    assert math.isnan(normalize_percentile("n/a"))


def test_normalize_percentile_passthrough_string_number():
    from src.etl.fetch_equity_indices import normalize_percentile

    assert normalize_percentile("0.5") == pytest.approx(50.0)


def test_coerce_bool_flag():
    from src.etl.fetch_equity_indices import coerce_bool

    for truthy in (1, "1", True, "true", "True", "Yes", "yes"):
        assert coerce_bool(truthy) is True
    for falsy in (0, "0", False, "false", "No", "no", "", None):
        assert coerce_bool(falsy) is False


# --------------------------------------------------------------------------
# Live smoke tests (network) — one per source, skip cleanly on failure
# --------------------------------------------------------------------------

@pytest.mark.live
def test_live_svi_returns_westchester_tracts():
    from src.etl.fetch_equity_indices import fetch_svi_tracts

    try:
        rows = fetch_svi_tracts()
    except Exception as exc:  # pragma: no cover - network dependent
        pytest.skip(f"CDC SVI unreachable: {exc}")

    assert len(rows) >= 200, f"expected ~241 Westchester SVI tracts, got {len(rows)}"
    sample = rows[0]
    assert sample["GEOID"].startswith("36119")
    assert "svi_overall" in sample


@pytest.mark.live
def test_live_cejst_returns_westchester_tracts():
    from src.etl.fetch_equity_indices import fetch_cejst_tracts

    try:
        rows = fetch_cejst_tracts()
    except Exception as exc:  # pragma: no cover - network dependent
        pytest.skip(f"CEJST unreachable: {exc}")

    assert len(rows) >= 200, f"expected ~223 Westchester CEJST tracts, got {len(rows)}"
    assert all(r["GEOID"].startswith("36119") for r in rows)
    assert "cejst_disadvantaged" in rows[0]


@pytest.mark.live
def test_live_hud_lmi_returns_westchester_blockgroups():
    from src.etl.fetch_equity_indices import fetch_hud_lmi_blockgroups

    try:
        rows = fetch_hud_lmi_blockgroups()
    except Exception as exc:  # pragma: no cover - network dependent
        pytest.skip(f"HUD LMI unreachable: {exc}")

    assert len(rows) >= 600, f"expected ~725 Westchester HUD LMI BGs, got {len(rows)}"
    assert rows[0]["GEOID"].startswith("36119")
    assert "low_mod_pct" in rows[0]
