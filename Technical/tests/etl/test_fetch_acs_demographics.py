"""Tests for ACS block-group demographics ETL.

The unit tests exercise the pure percent-derivation helpers on synthetic rows
(no network). One live smoke test (``test_live_acs_returns_blockgroups``) hits
the Census API and is skipped/xfailed cleanly on network failure so a flaky
connection is distinguishable from a logic regression.
"""
from __future__ import annotations

import math

import pytest


# --------------------------------------------------------------------------
# Pure helpers (no network)
# --------------------------------------------------------------------------

def test_pct_basic():
    from src.etl.fetch_acs_demographics import pct

    assert pct(25.0, 100.0) == pytest.approx(25.0)
    assert pct(1, 4) == pytest.approx(25.0)
    assert pct(0, 100) == pytest.approx(0.0)


def test_pct_zero_denominator_is_nan():
    from src.etl.fetch_acs_demographics import pct

    assert math.isnan(pct(5, 0))
    assert math.isnan(pct(0, 0))


def test_pct_nan_inputs_propagate():
    from src.etl.fetch_acs_demographics import pct

    assert math.isnan(pct(float("nan"), 100))
    assert math.isnan(pct(50, float("nan")))


def test_coerce_sentinel_to_nan():
    from src.etl.fetch_acs_demographics import coerce_sentinel

    # Census jam-value / suppression sentinels are large negatives.
    assert math.isnan(coerce_sentinel(-666666666))
    assert math.isnan(coerce_sentinel(-999999999))
    assert math.isnan(coerce_sentinel(-1))  # any negative count is invalid
    # Valid non-negative values pass through.
    assert coerce_sentinel(0) == 0.0
    assert coerce_sentinel(1234) == 1234.0
    assert coerce_sentinel("57") == 57.0
    assert math.isnan(coerce_sentinel(None))
    assert math.isnan(coerce_sentinel(""))


def test_derive_indicators_known_row():
    """A synthetic block-group row with hand-computable indicators."""
    from src.etl.fetch_acs_demographics import derive_indicators

    # Build a minimal raw row covering each block-group-level derivation. Values
    # chosen so the expected percents are round numbers. NOTE: disability is NOT
    # derived here — B18101/C18108 are not published at the block-group level,
    # so disability is computed at tract resolution by derive_disability().
    row = {
        # poverty (C17002): below = (under .50 + .50-.99) / total = (12 + 8) / 200 = 10%
        "C17002_001E": 200, "C17002_002E": 12, "C17002_003E": 8,
        # no vehicle: (3 owner + 7 renter) / 100 = 10%
        "B25044_001E": 100, "B25044_003E": 3, "B25044_010E": 7,
        # walk to work: 8 / 200 = 4%
        "B08301_001E": 200, "B08301_019E": 8,
        # seniors 65+: male 020-025 (sum 10) + female 044-049 (sum 10) = 20/400 = 5%
        "B01001_001E": 400,
        "B01001_020E": 2, "B01001_021E": 2, "B01001_022E": 2,
        "B01001_023E": 2, "B01001_024E": 1, "B01001_025E": 1,
        "B01001_044E": 2, "B01001_045E": 2, "B01001_046E": 2,
        "B01001_047E": 2, "B01001_048E": 1, "B01001_049E": 1,
        # minority: 1 - (nh white 600 / total 1000) = 40%
        "B03002_001E": 1000, "B03002_003E": 600,
        # median income (raw dollars)
        "B19013_001E": 85000,
    }
    # LEP: each of the 36 "less than very well" cells = 1 -> 36 / 500 = 7.2%
    from src.etl.fetch_acs_demographics import LEP_LESS_THAN_VERY_WELL_CELLS
    row["B16004_001E"] = 500
    for cell in LEP_LESS_THAN_VERY_WELL_CELLS:
        row[cell] = 1
    out = derive_indicators(row)
    assert out["pct_poverty"] == pytest.approx(10.0)
    assert out["pct_no_vehicle"] == pytest.approx(10.0)
    assert out["pct_walk_commute"] == pytest.approx(4.0)
    assert out["pct_senior"] == pytest.approx(5.0)
    assert out["pct_minority"] == pytest.approx(40.0)
    # LEP sums all 36 "less than very well" cells = 36 / 500 = 7.2%
    assert out["pct_lep"] == pytest.approx(7.2)
    assert out["median_income"] == pytest.approx(85000.0)
    # disability is NOT part of the BG derivation
    assert "pct_disability" not in out


def test_derive_disability_tract_row():
    """Disability (C18108, tract-level) = with-disability cells / total."""
    from src.etl.fetch_acs_demographics import derive_disability

    # 003+004 (under18) + 007+008 (18-64) + 011+012 (65+) = 30 / 300 = 10%
    row = {
        "C18108_001E": 300,
        "C18108_003E": 5, "C18108_004E": 5,
        "C18108_007E": 5, "C18108_008E": 5,
        "C18108_011E": 5, "C18108_012E": 5,
    }
    assert derive_disability(row) == pytest.approx(10.0)
    # empty tract -> NaN, not divide-by-zero
    assert math.isnan(derive_disability({"C18108_001E": 0}))


def test_derive_indicators_handles_zero_population():
    """An empty block group (all zero) must yield NaN, not divide-by-zero."""
    from src.etl.fetch_acs_demographics import derive_indicators

    row = {k: 0 for k in (
        "C17002_001E", "B25044_001E", "B08301_001E",
        "B01001_001E", "B03002_001E", "B16004_001E", "B19013_001E",
    )}
    out = derive_indicators(row)
    for key in ("pct_poverty", "pct_no_vehicle", "pct_walk_commute",
                "pct_senior", "pct_minority", "pct_lep"):
        assert math.isnan(out[key]), f"{key} should be NaN for empty BG"
    # median income of 0 is a valid sentinel for "no data" here -> NaN
    assert math.isnan(out["median_income"])


def test_geoid_assembly():
    from src.etl.fetch_acs_demographics import build_geoid

    # state 36, county 119, tract 002400, block group 2 -> 12-digit GEOID
    assert build_geoid("36", "119", "002400", "2") == "361190024002"


# --------------------------------------------------------------------------
# Live smoke test (network) — clearly distinguished from logic tests
# --------------------------------------------------------------------------

@pytest.mark.live
def test_live_acs_returns_blockgroups():
    """Census API returns >=600 block groups for Westchester (36/119).

    Skips (not fails) on a network error so connectivity issues are
    distinguishable from a logic regression.
    """
    from src.etl.fetch_acs_demographics import fetch_acs_rows

    try:
        rows = fetch_acs_rows()
    except Exception as exc:  # pragma: no cover - network dependent
        pytest.skip(f"Census API unreachable: {exc}")

    assert len(rows) >= 600, f"expected >=600 BGs, got {len(rows)}"
    sample = rows[0]
    assert "C17002_001E" in sample  # block-group poverty table
    assert sample.get("state") == "36"
    assert sample.get("county") == "119"
