#!/usr/bin/env python3
"""Fetch ACS 5-year block-group demographics for Westchester County (36/119).

Pulls the American Community Survey 2022 5-year estimates for every block group
in Westchester County via the Census API, derives 8 equity / accessibility
indicators, joins them to TIGER 2024 block-group geometry, writes parquet +
GeoJSON (EPSG:4326), and tiles to PMTiles for the public webmap.

Indicators derived (each a percent 0-100 unless noted):
  pct_poverty       (C17002_002E + C17002_003E) / C17002_001E
  pct_no_vehicle    (B25044_003E + B25044_010E) / B25044_001E
  pct_walk_commute  B08301_019E / B08301_001E
  pct_disability    sum(with-disability cells) / C18108_001E  [TRACT resolution]
  pct_senior        sum(65+ male+female cells) / B01001_001E
  pct_minority      1 - (B03002_003E / B03002_001E)  [1 - non-Hispanic white]
  pct_lep           sum("less than very well" cells) / B16004_001E
  median_income     B19013_001E  (raw dollars, NOT a percent)

Cell-set caveats (verified against the live ACS 2022 group definitions AND
their block-group-level availability):
  * Poverty uses C17002 (ratio of income to poverty), NOT B17001. The detailed
    poverty-by-sex-by-age table B17001 is NOT published at the block-group
    level (every BG cell is null); C17002 IS. Below poverty = the under-0.50 and
    0.50-0.99 ratio cells (_002E + _003E) over the total (_001E).
  * Disability is TRACT resolution, not block group. NO disability table
    (B18101, C18108, ...) is published at the block-group level — every BG cell
    is null. We therefore pull C18108 at the tract level and broadcast each
    tract's rate to all its block groups (GEOID[:11]). The numerator is the six
    "with N type(s) of disability" cells across the 3 age bands:
    003,004 (under 18) + 007,008 (18-64) + 011,012 (65+); denom C18108_001E.
    The output column is flagged via DISABILITY_RESOLUTION = "tract".
  * Senior 65+ (B01001): male 020-025 (65+) + female 044-049 (65+). Cell _020E
    is "Male: 65 and 66 years", _044E is "Female: 65 and 66 years".
  * Limited English (B16004): the standard LEP definition is "speak English
    less than very well" = ("well" + "not well" + "not at all"). For each of the
    12 language x age blocks we take the 3 cells after the "very well" cell.
    36 cells total — see LEP_LESS_THAN_VERY_WELL_CELLS.

Sentinels: ACS suppression / jam values (-666666666, -999999999, any negative)
are coerced to NaN. median_income of 0 is treated as no-data (NaN).

Sources:
  ACS: https://api.census.gov/data/2022/acs/acs5
  TIGER block groups: https://www2.census.gov/geo/tiger/TIGER2024/BG/tl_2024_36_bg.zip

Acquisition date: 2026-05-28
Author: Westchester Sidewalks project, Phase 3 / Task 3.A

Usage:
    python fetch_acs_demographics.py            # full ETL + tiling
    python fetch_acs_demographics.py --no-tiles # skip the PMTiles step
"""
from __future__ import annotations

import io
import json
import math
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from subprocess import run

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]  # .../Westchester
PROCESSED_DIR = REPO_ROOT / "Technical" / "data" / "processed"
WEBMAP_DATA_DIR = REPO_ROOT / "Technical" / "src" / "webmap" / "public" / "data"
PARQUET_PATH = PROCESSED_DIR / "acs_blockgroups.parquet"
GEOJSON_PATH = PROCESSED_DIR / "acs_blockgroups.geojson"
PMTILES_PATH = WEBMAP_DATA_DIR / "overlays-demographics.pmtiles"
MUNICIPALITIES_PATH = WEBMAP_DATA_DIR / "municipalities.geojson"

# ---------------------------------------------------------------------------
# Census API config
# ---------------------------------------------------------------------------
ACS_YEAR = 2022
ACS_BASE = f"https://api.census.gov/data/{ACS_YEAR}/acs/acs5"
STATE_FIPS = "36"
COUNTY_FIPS = "119"
TIGER_BG_URL = "https://www2.census.gov/geo/tiger/TIGER2024/BG/tl_2024_36_bg.zip"

# The Census API now REQUIRES a key for the acs5 detail endpoint (keyless access
# was deprecated — every keyless request returns a "Missing Key" HTML page).
# Provide it via the CENSUS_API_KEY environment variable. Never hardcode the key
# here: this repository is intended for public release. Get a free key at
# https://api.census.gov/data/key_signup.html


def _census_key() -> str:
    key = os.environ.get("CENSUS_API_KEY")
    if not key:
        raise SystemExit(
            "CENSUS_API_KEY environment variable not set. "
            "Get a free key at https://api.census.gov/data/key_signup.html "
            "and export CENSUS_API_KEY=<key> before running."
        )
    return key

# Negative-sentinel threshold: any value < this is a suppression / jam value.
# ACS uses -666666666, -999999999, -888888888, etc. Treat any negative count
# as invalid.
SENTINEL_MAX = 0

# --- Variable cell sets ----------------------------------------------------
# Poverty via C17002 (ratio of income to poverty) — B17001 is null at BG level.
POVERTY_DENOM = "C17002_001E"
POVERTY_NUMER = ["C17002_002E", "C17002_003E"]  # under .50 + .50-.99 = below poverty

VEHICLE_DENOM = "B25044_001E"
VEHICLE_NUMER = ["B25044_003E", "B25044_010E"]

WALK_DENOM = "B08301_001E"
WALK_NUMER = "B08301_019E"

# Disability via C18108 at TRACT level (no disability table exists at BG level).
DISABILITY_RESOLUTION = "tract"
DISABILITY_DENOM = "C18108_001E"
DISABILITY_CELLS = [
    "C18108_003E", "C18108_004E",  # under 18: one type / two-plus
    "C18108_007E", "C18108_008E",  # 18-64
    "C18108_011E", "C18108_012E",  # 65+
]

SENIOR_DENOM = "B01001_001E"
SENIOR_CELLS = [
    "B01001_020E", "B01001_021E", "B01001_022E",
    "B01001_023E", "B01001_024E", "B01001_025E",  # male 65+
    "B01001_044E", "B01001_045E", "B01001_046E",
    "B01001_047E", "B01001_048E", "B01001_049E",  # female 65+
]

MINORITY_DENOM = "B03002_001E"
MINORITY_NHWHITE = "B03002_003E"

LEP_DENOM = "B16004_001E"


def _lep_cells() -> list[str]:
    """The 36 "speak English less than very well" cells of table B16004.

    B16004 lays out, for each of 3 age groups (5-17, 18-64, 65+) and 4 language
    families (Spanish, other Indo-European, Asian/Pacific Island, other), a
    5-cell block: [block-total, "very well", "well", "not well", "not at all"].
    LEP = the last 3 cells of each block. The 12 block-total cells are at
    004,009,014,019, 026,031,036,041, 048,053,058,063; the 3 LEP cells follow
    each block-total at offsets +2,+3,+4.
    """
    block_starts = [4, 9, 14, 19, 26, 31, 36, 41, 48, 53, 58, 63]
    cells: list[str] = []
    for start in block_starts:
        for off in (2, 3, 4):  # "well", "not well", "not at all"
            cells.append(f"B16004_{start + off:03d}E")
    return cells


LEP_LESS_THAN_VERY_WELL_CELLS = _lep_cells()

MEDIAN_INCOME = "B19013_001E"

# Block-group-level E-columns, in request order. The ACS API caps ~50 vars per
# call, so we batch. Disability is excluded here (pulled at tract level below).
ALL_VARS: list[str] = (
    [POVERTY_DENOM] + POVERTY_NUMER
    + [VEHICLE_DENOM] + VEHICLE_NUMER
    + [WALK_DENOM, WALK_NUMER]
    + [SENIOR_DENOM] + SENIOR_CELLS
    + [MINORITY_DENOM, MINORITY_NHWHITE]
    + [LEP_DENOM] + LEP_LESS_THAN_VERY_WELL_CELLS
    + [MEDIAN_INCOME]
)
# De-dup while preserving order.
ALL_VARS = list(dict.fromkeys(ALL_VARS))

# Tract-level vars (disability only) — broadcast to BGs by tract GEOID prefix.
TRACT_VARS: list[str] = [DISABILITY_DENOM] + DISABILITY_CELLS

MAX_VARS_PER_CALL = 48  # leave headroom under the ~50 cap


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested, no network)
# ---------------------------------------------------------------------------

def coerce_sentinel(value) -> float:
    """Coerce an ACS cell to float, mapping sentinels / blanks / negatives to NaN."""
    if value is None or value == "":
        return float("nan")
    try:
        f = float(value)
    except (TypeError, ValueError):
        return float("nan")
    if math.isnan(f):
        return float("nan")
    if f < SENTINEL_MAX:  # any negative count is a suppression / jam value
        return float("nan")
    return f


def pct(numer: float, denom: float) -> float:
    """Return 100 * numer / denom, or NaN when denom is 0 / NaN / numer NaN."""
    try:
        numer = float(numer)
        denom = float(denom)
    except (TypeError, ValueError):
        return float("nan")
    if math.isnan(numer) or math.isnan(denom) or denom == 0:
        return float("nan")
    return 100.0 * numer / denom


def _sum_cells(row: dict, cells: list[str]) -> float:
    """Sum the given cells of a row with sentinel coercion; NaN if any is NaN."""
    total = 0.0
    for c in cells:
        v = coerce_sentinel(row.get(c))
        if math.isnan(v):
            return float("nan")
        total += v
    return total


def derive_indicators(row: dict) -> dict:
    """Derive the 7 block-group-level indicators from a raw ACS row.

    Disability is NOT included — it is not published at the block-group level
    and is derived separately at tract resolution by ``derive_disability``.
    """
    g = lambda k: coerce_sentinel(row.get(k))

    pct_poverty = pct(_sum_cells(row, POVERTY_NUMER), g(POVERTY_DENOM))
    pct_no_vehicle = pct(_sum_cells(row, VEHICLE_NUMER), g(VEHICLE_DENOM))
    pct_walk = pct(g(WALK_NUMER), g(WALK_DENOM))
    pct_senior = pct(_sum_cells(row, SENIOR_CELLS), g(SENIOR_DENOM))

    white_share = pct(g(MINORITY_NHWHITE), g(MINORITY_DENOM))
    pct_minority = float("nan") if math.isnan(white_share) else 100.0 - white_share

    pct_lep = pct(_sum_cells(row, LEP_LESS_THAN_VERY_WELL_CELLS), g(LEP_DENOM))

    inc = g(MEDIAN_INCOME)
    median_income = float("nan") if (math.isnan(inc) or inc == 0) else inc

    return {
        "pct_poverty": pct_poverty,
        "pct_no_vehicle": pct_no_vehicle,
        "pct_walk_commute": pct_walk,
        "pct_senior": pct_senior,
        "pct_minority": pct_minority,
        "pct_lep": pct_lep,
        "median_income": median_income,
    }


def derive_disability(row: dict) -> float:
    """Derive % with a disability from a tract-level C18108 row."""
    return pct(_sum_cells(row, DISABILITY_CELLS), coerce_sentinel(row.get(DISABILITY_DENOM)))


def build_geoid(state: str, county: str, tract: str, block_group: str) -> str:
    """Assemble a 12-digit block-group GEOID from its component FIPS parts."""
    return f"{state}{county}{tract}{block_group}"


# ---------------------------------------------------------------------------
# Network: ACS pull
# ---------------------------------------------------------------------------

def _chunked(seq: list[str], n: int) -> list[list[str]]:
    return [seq[i:i + n] for i in range(0, len(seq), n)]


def _api_get(variables: list[str], geography: str = "block group") -> list[list[str]]:
    """One ACS API call for the given variables over Westchester ``geography``.

    The Census API needs literal ``%20`` for the spaces in ``block group`` and
    in the ``in`` clause (``urllib.urlencode`` would emit ``+`` which the API
    rejects), so the query string is assembled by hand with ``quote``.
    """
    q = urllib.parse.quote
    query = (
        f"get={q(','.join(variables), safe=',')}"
        f"&for={q(f'{geography}:*', safe=':*')}"
        f"&in={q(f'state:{STATE_FIPS} county:{COUNTY_FIPS}', safe=':')}"
        f"&key={_census_key()}"
    )
    url = f"{ACS_BASE}?{query}"
    print(f"  GET {len(variables)} vars from {ACS_BASE} ({geography}:* in "
          f"{STATE_FIPS}/{COUNTY_FIPS})", file=sys.stderr)
    try:
        with urllib.request.urlopen(url, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # one retry on rate-limit
        if exc.code == 429:
            print("  429 rate-limited, retrying once...", file=sys.stderr)
            with urllib.request.urlopen(url, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        raise


def fetch_tract_rows() -> dict[str, dict]:
    """Fetch tract-level disability vars, keyed by 11-digit tract GEOID."""
    table = _api_get(TRACT_VARS, geography="tract")
    header = table[0]
    out: dict[str, dict] = {}
    for raw in table[1:]:
        rec = dict(zip(header, raw))
        tract_geoid = f"{rec['state']}{rec['county']}{rec['tract']}"
        out[tract_geoid] = rec
    print(f"  -> {len(out)} tracts (disability)", file=sys.stderr)
    return out


def fetch_acs_rows() -> list[dict]:
    """Fetch all variables for all Westchester block groups, joined by GEOID.

    Batches the variable list into <=MAX_VARS_PER_CALL calls (the API caps ~50),
    then merges each batch on the (state, county, tract, block group) key.
    """
    # Geography identifier columns the API returns appended to every call.
    geo_keys = ("state", "county", "tract", "block group")
    merged: dict[tuple, dict] = {}

    for batch in _chunked(ALL_VARS, MAX_VARS_PER_CALL):
        table = _api_get(batch)
        header = table[0]
        for raw in table[1:]:
            rec = dict(zip(header, raw))
            key = tuple(rec[k] for k in geo_keys)
            merged.setdefault(key, {}).update(rec)

    rows: list[dict] = []
    for rec in merged.values():
        rec["GEOID"] = build_geoid(
            rec["state"], rec["county"], rec["tract"], rec["block group"]
        )
        rows.append(rec)
    print(f"  -> {len(rows)} block groups", file=sys.stderr)
    return rows


# ---------------------------------------------------------------------------
# Geometry + join + outputs
# ---------------------------------------------------------------------------

def _load_tiger_blockgroups():
    """Download TIGER 2024 NY block groups, filter to 119, reproject to 4326."""
    import geopandas as gpd

    print(f"  downloading TIGER block groups: {TIGER_BG_URL}", file=sys.stderr)
    with urllib.request.urlopen(TIGER_BG_URL, timeout=180) as resp:
        data = resp.read()
    with tempfile.TemporaryDirectory() as tmp:
        zf = zipfile.ZipFile(io.BytesIO(data))
        zf.extractall(tmp)
        shp = next(Path(tmp).glob("*.shp"))
        gdf = gpd.read_file(shp)
    gdf = gdf[gdf["COUNTYFP"] == COUNTY_FIPS].copy()
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    print(f"  -> {len(gdf)} TIGER block-group polygons (county {COUNTY_FIPS})",
          file=sys.stderr)
    return gdf[["GEOID", "geometry"]]


def _maybe_join_municipality(gdf):
    """Best-effort spatial join of a 'municipality' name from municipalities.geojson."""
    import geopandas as gpd

    if not MUNICIPALITIES_PATH.exists():
        return gdf
    try:
        muni = gpd.read_file(MUNICIPALITIES_PATH)[["name", "geometry"]]
        if muni.crs is None or muni.crs.to_epsg() != 4326:
            muni = muni.to_crs(epsg=4326)
        # Assign the municipality whose polygon contains the BG centroid. NY's
        # overlapping city/town/village system can match a point to >1 polygon,
        # so keep the first match per BG to preserve a 1:1 length.
        cent = gdf[["GEOID", "geometry"]].copy()
        cent["geometry"] = cent.geometry.representative_point()
        joined = gpd.sjoin(cent, muni, how="left", predicate="within")
        joined = joined[~joined.index.duplicated(keep="first")]
        name_by_geoid = dict(zip(joined["GEOID"], joined["name"]))
        gdf = gdf.copy()
        gdf["municipality"] = gdf["GEOID"].map(name_by_geoid)
    except Exception as exc:  # pragma: no cover - optional convenience
        print(f"  !! municipality join skipped: {exc}", file=sys.stderr)
    return gdf


INDICATOR_COLS = [
    "pct_poverty", "pct_no_vehicle", "pct_walk_commute", "pct_disability",
    "pct_senior", "pct_minority", "pct_lep", "median_income",
]


def build_geodataframe():
    """Run the full ACS pull + geometry join, returning a 4326 GeoDataFrame."""
    import geopandas as gpd
    import pandas as pd

    rows = fetch_acs_rows()
    tract_disability = fetch_tract_rows()  # tract GEOID -> raw C18108 row

    records = []
    for r in rows:
        geoid = r["GEOID"]
        rec = {"GEOID": geoid}
        rec.update(derive_indicators(r))
        # Disability: broadcast the parent tract's rate (tract = GEOID[:11]).
        trow = tract_disability.get(geoid[:11])
        rec["pct_disability"] = derive_disability(trow) if trow else float("nan")
        records.append(rec)
    acs_df = pd.DataFrame.from_records(records)

    geo = _load_tiger_blockgroups()
    gdf = geo.merge(acs_df, on="GEOID", how="left")
    gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs="EPSG:4326")[
        ["GEOID"] + INDICATOR_COLS + ["geometry"]
    ]
    gdf = _maybe_join_municipality(gdf)

    # A BG is "matched" if it picked up the always-populated senior denominator
    # indicator; poverty/etc. can be legitimately NaN for tiny/empty BGs.
    n_unmatched = gdf["pct_senior"].isna().sum()
    if n_unmatched:
        print(f"  !! {n_unmatched} BG polygons had no ACS match", file=sys.stderr)
    return gdf


def write_outputs(gdf) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(PARQUET_PATH)
    if GEOJSON_PATH.exists():
        GEOJSON_PATH.unlink()
    gdf.to_file(GEOJSON_PATH, driver="GeoJSON")
    print(f"Wrote {PARQUET_PATH} and {GEOJSON_PATH} ({len(gdf)} features)",
          file=sys.stderr)


# ---------------------------------------------------------------------------
# Tiling
# ---------------------------------------------------------------------------

def _to_wsl_path(p: Path) -> str:
    p = Path(p).resolve()
    posix = p.as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def build_tiles() -> None:
    """Tile the demographics GeoJSON (already 4326) to PMTiles via WSL tippecanoe."""
    PMTILES_PATH.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "wsl", "tippecanoe",
        "-zg",
        "--minimum-zoom=8",
        "--maximum-zoom=14",
        "-l", "demographics",
        "--drop-densest-as-needed",
        "--force",
        "-o", _to_wsl_path(PMTILES_PATH),
        _to_wsl_path(GEOJSON_PATH),
    ]
    run(cmd, check=True)
    print(f"Wrote {PMTILES_PATH} "
          f"({PMTILES_PATH.stat().st_size / 1_000_000:.2f} MB)", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    do_tiles = "--no-tiles" not in argv

    print(f"Fetching ACS {ACS_YEAR} 5-yr block-group demographics for "
          f"Westchester ({STATE_FIPS}/{COUNTY_FIPS})...", file=sys.stderr)
    gdf = build_geodataframe()
    write_outputs(gdf)

    # County-wide population-weighted sanity check on poverty.
    print("Indicator summary (unweighted mean across BGs):", file=sys.stderr)
    for col in INDICATOR_COLS:
        s = gdf[col].dropna()
        if len(s):
            print(f"  {col:18s} mean={s.mean():,.2f}  n={len(s)}", file=sys.stderr)

    if do_tiles:
        build_tiles()
    else:
        print("Skipping PMTiles (--no-tiles).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
