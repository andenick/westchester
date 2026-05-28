#!/usr/bin/env python3
"""Fetch equity / environmental-justice index overlays for Westchester County.

Pulls three headline equity screens, clips each to Westchester County
(state 36 / county 119), joins to TIGER 2024 geometry, writes parquet + GeoJSON
(EPSG:4326), and tiles both layers to a single PMTiles archive for the public
webmap.

Sources (each independent; honesty rule applies — a source that is unreachable
yields an empty-but-valid contribution and is documented, never fabricated):

  1. CDC/ATSDR Social Vulnerability Index (SVI) 2022 — TRACT level.
     Per-state CSV download:
       https://svi.cdc.gov/Documents/Data/2022/csv/states/NewYork.csv
     Filtered to FIPS starting '36119'. We keep the overall percentile
     RPL_THEMES plus the four theme percentiles RPL_THEME1..4 (each published
     as a 0-1 proportion; surfaced here as 0-100). SVI tracts are 2020-vintage,
     matching TIGER 2024 tract GEOIDs.

  2. CEJST — Climate & Economic Justice Screening Tool (Justice40) v2.0 — TRACT
     level. The federal geoplatform host
     (static-data-screeningtool.geoplatform.gov) was decommissioned in 2025, so
     we read the publicly-archived CEJST v2.0 ArcGIS FeatureService instead:
       https://services.arcgis.com/jIL9msH9OI208GCb/arcgis/rest/services/CEJST_v2/FeatureServer/0
     Filtered on GEOID10 LIKE '36119%'. We keep the headline
     `Identified_as_disadvantaged` boolean plus two burden indicators
     (low-income flag, energy-burden percentile). NOTE: CEJST tract IDs are
     2010-vintage; ~98% align with 2020 tract boundaries but a handful will not
     join to a TIGER 2024 polygon and are dropped (documented at runtime).

  3. HUD Low-to-Moderate Income (LMISD) — BLOCK-GROUP level. ArcGIS
     FeatureService:
       https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/LOW_MOD_INCOME_BY_BG/FeatureServer/0
     Filtered on State='36' AND County='119'. We keep Lowmod_pct (share of
     households earning <=80% of area median income, 0-1).

Optional sources intentionally SKIPPED for v1 (documented, not fabricated):
  * EPA EJScreen — block-group, but the only clean bulk distribution is a
    multi-GB national CSV (gaftp.epa.gov/EJScreen/) with no server-side county
    filter; not worth the download for v1. Re-add if a state/county-clipped
    extract becomes available.
  * USDOT ETC Explorer — tract-level transportation disadvantage; no stable
    public bulk endpoint with a county filter at time of writing.

Outputs:
  Technical/data/processed/equity_tracts.parquet + .geojson   (SVI + CEJST)
  Technical/data/processed/equity_blockgroups.parquet + .geojson  (HUD LMI)
  Technical/src/webmap/public/data/overlays-equity.pmtiles
      layers: equity_tracts, equity_bg

Acquisition date: 2026-05-28
Author: Westchester Sidewalks project, Phase 3 / Task 3.B

Usage:
    python fetch_equity_indices.py             # full ETL + tiling
    python fetch_equity_indices.py --no-tiles  # skip the PMTiles step
"""
from __future__ import annotations

import csv
import io
import json
import math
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

TRACTS_PARQUET = PROCESSED_DIR / "equity_tracts.parquet"
TRACTS_GEOJSON = PROCESSED_DIR / "equity_tracts.geojson"
BG_PARQUET = PROCESSED_DIR / "equity_blockgroups.parquet"
BG_GEOJSON = PROCESSED_DIR / "equity_blockgroups.geojson"
PMTILES_PATH = WEBMAP_DATA_DIR / "overlays-equity.pmtiles"
ACS_BG_PARQUET = PROCESSED_DIR / "acs_blockgroups.parquet"  # reuse BG geometry

# ---------------------------------------------------------------------------
# Source config
# ---------------------------------------------------------------------------
STATE_FIPS = "36"
COUNTY_FIPS = "119"
COUNTY_PREFIX = STATE_FIPS + COUNTY_FIPS  # "36119"

SVI_CSV_URL = "https://svi.cdc.gov/Documents/Data/2022/csv/states/NewYork.csv"

CEJST_FS_URL = (
    "https://services.arcgis.com/jIL9msH9OI208GCb/arcgis/rest/services/"
    "CEJST_v2/FeatureServer/0"
)
CEJST_FIELDS = {
    "GEOID10": "GEOID",
    "Identified_as_disadvantaged": "cejst_disadvantaged",
    "Is_low_income_": "cejst_low_income",
    "Energy_burden__percentile_": "cejst_energy_burden_pctl",
}

HUD_FS_URL = (
    "https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/"
    "LOW_MOD_INCOME_BY_BG/FeatureServer/0"
)

TIGER_TRACT_URL = "https://www2.census.gov/geo/tiger/TIGER2024/TRACT/tl_2024_36_tract.zip"

_USER_AGENT = "Westchester-Sidewalks-ETL/1.0 (+public webmap; equity overlays)"

# SVI suppression / no-data sentinel.
SVI_SENTINEL = -999


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested, no network)
# ---------------------------------------------------------------------------

def keep_westchester(rows: list[dict], key: str = "GEOID") -> list[dict]:
    """Keep only rows whose FIPS ``key`` value begins with '36119'.

    Works for both 11-digit tract GEOIDs and 12-digit block-group GEOIDs, since
    both share the state(2)+county(3) prefix. Empty / missing keys are dropped.
    """
    out: list[dict] = []
    for r in rows:
        v = r.get(key)
        if v and str(v).startswith(COUNTY_PREFIX):
            out.append(r)
    return out


def normalize_percentile(value) -> float:
    """Scale a 0-1 proportion to a 0-100 percentile; sentinels / blanks -> NaN.

    SVI publishes its RPL_* fields as 0-1 proportions and uses -999 for
    suppressed / no-data tracts. Blank strings and non-numeric values also map
    to NaN.
    """
    if value is None or value == "":
        return float("nan")
    try:
        f = float(value)
    except (TypeError, ValueError):
        return float("nan")
    if math.isnan(f) or f <= SVI_SENTINEL:
        return float("nan")
    return 100.0 * f


def coerce_bool(value) -> bool:
    """Coerce an ArcGIS / CSV flag (1/0, true/false, yes/no) to a Python bool."""
    if value is True:
        return True
    if value is False or value is None:
        return False
    s = str(value).strip().lower()
    return s in ("1", "true", "yes", "y", "t")


# ---------------------------------------------------------------------------
# Network helpers
# ---------------------------------------------------------------------------

def _http_get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _arcgis_query(base_url: str, where: str, out_fields: list[str]) -> list[dict]:
    """Page through an ArcGIS FeatureServer query, returning attribute dicts.

    Geometry is NOT requested here (we join to TIGER polygons by GEOID); this
    keeps the payload small and avoids the server's geometry record cap.
    """
    records: list[dict] = []
    offset = 0
    page = 1000
    while True:
        params = {
            "where": where,
            "outFields": ",".join(out_fields),
            "returnGeometry": "false",
            "resultOffset": str(offset),
            "resultRecordCount": str(page),
            "f": "json",
        }
        url = f"{base_url}/query?{urllib.parse.urlencode(params)}"
        data = json.loads(_http_get(url, timeout=120).decode("utf-8"))
        if "error" in data:
            raise RuntimeError(f"ArcGIS error: {data['error']}")
        feats = data.get("features", [])
        records.extend(f["attributes"] for f in feats)
        if not data.get("exceededTransferLimit") or not feats:
            break
        offset += len(feats)
    return records


# ---------------------------------------------------------------------------
# Source fetchers
# ---------------------------------------------------------------------------

def fetch_svi_tracts() -> list[dict]:
    """Fetch CDC SVI 2022 NY tract CSV, clipped to Westchester (36119).

    Returns one dict per tract with the overall + 4 theme percentiles on 0-100.
    """
    print(f"  GET SVI: {SVI_CSV_URL}", file=sys.stderr)
    raw = _http_get(SVI_CSV_URL, timeout=120).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    out: list[dict] = []
    for row in reader:
        fips = (row.get("FIPS") or "").strip()
        if not fips.startswith(COUNTY_PREFIX):
            continue
        out.append({
            "GEOID": fips,
            "svi_overall": normalize_percentile(row.get("RPL_THEMES")),
            "svi_theme1_socioeconomic": normalize_percentile(row.get("RPL_THEME1")),
            "svi_theme2_household": normalize_percentile(row.get("RPL_THEME2")),
            "svi_theme3_minority_lang": normalize_percentile(row.get("RPL_THEME3")),
            "svi_theme4_housing_transport": normalize_percentile(row.get("RPL_THEME4")),
        })
    print(f"  -> {len(out)} SVI tracts (Westchester)", file=sys.stderr)
    return out


def fetch_cejst_tracts() -> list[dict]:
    """Fetch CEJST v2.0 disadvantaged-community tracts, clipped to 36119."""
    print(f"  GET CEJST: {CEJST_FS_URL}", file=sys.stderr)
    raw = _arcgis_query(
        CEJST_FS_URL,
        where=f"GEOID10 LIKE '{COUNTY_PREFIX}%'",
        out_fields=list(CEJST_FIELDS.keys()),
    )
    out: list[dict] = []
    for rec in raw:
        geoid = str(rec.get("GEOID10") or "")
        if not geoid.startswith(COUNTY_PREFIX):
            continue
        out.append({
            "GEOID": geoid,
            "cejst_disadvantaged": coerce_bool(rec.get("Identified_as_disadvantaged")),
            "cejst_low_income": coerce_bool(rec.get("Is_low_income_")),
            "cejst_energy_burden_pctl": _num_or_nan(rec.get("Energy_burden__percentile_")),
        })
    n_dis = sum(1 for r in out if r["cejst_disadvantaged"])
    print(f"  -> {len(out)} CEJST tracts ({n_dis} disadvantaged)", file=sys.stderr)
    return out


def fetch_hud_lmi_blockgroups() -> list[dict]:
    """Fetch HUD LMISD low-mod share per Westchester block group."""
    print(f"  GET HUD LMI: {HUD_FS_URL}", file=sys.stderr)
    raw = _arcgis_query(
        HUD_FS_URL,
        where=f"State='{STATE_FIPS}' AND County='{COUNTY_FIPS}'",
        out_fields=["GEOID", "Lowmod_pct", "Lowmoduniv"],
    )
    out: list[dict] = []
    for rec in raw:
        geoid = str(rec.get("GEOID") or "")
        if not geoid.startswith(COUNTY_PREFIX):
            continue
        out.append({
            "GEOID": geoid,
            "low_mod_pct": normalize_percentile(rec.get("Lowmod_pct")),
        })
    print(f"  -> {len(out)} HUD LMI block groups", file=sys.stderr)
    return out


def _num_or_nan(value) -> float:
    if value is None or value == "":
        return float("nan")
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


# ---------------------------------------------------------------------------
# Geometry + join + outputs
# ---------------------------------------------------------------------------

def _load_tiger_tracts():
    """Download TIGER 2024 NY tracts, filter to county 119, reproject to 4326."""
    import geopandas as gpd

    print(f"  downloading TIGER tracts: {TIGER_TRACT_URL}", file=sys.stderr)
    data = _http_get(TIGER_TRACT_URL, timeout=180)
    with tempfile.TemporaryDirectory() as tmp:
        zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
        shp = next(Path(tmp).glob("*.shp"))
        gdf = gpd.read_file(shp)
    gdf = gdf[gdf["COUNTYFP"] == COUNTY_FIPS].copy()
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    print(f"  -> {len(gdf)} TIGER tract polygons (county {COUNTY_FIPS})",
          file=sys.stderr)
    return gdf[["GEOID", "geometry"]]


def _load_blockgroup_geometry():
    """Reuse the committed ACS block-group geometry, or pull TIGER BG fresh."""
    import geopandas as gpd

    if ACS_BG_PARQUET.exists():
        print(f"  reusing BG geometry: {ACS_BG_PARQUET}", file=sys.stderr)
        gdf = gpd.read_parquet(ACS_BG_PARQUET)[["GEOID", "geometry"]].copy()
        if gdf.crs is None or gdf.crs.to_epsg() != 4326:
            gdf = gdf.to_crs(epsg=4326)
        return gdf

    bg_url = "https://www2.census.gov/geo/tiger/TIGER2024/BG/tl_2024_36_bg.zip"
    print(f"  downloading TIGER block groups: {bg_url}", file=sys.stderr)
    data = _http_get(bg_url, timeout=180)
    with tempfile.TemporaryDirectory() as tmp:
        zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
        shp = next(Path(tmp).glob("*.shp"))
        gdf = gpd.read_file(shp)
    gdf = gdf[gdf["COUNTYFP"] == COUNTY_FIPS].copy()
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    return gdf[["GEOID", "geometry"]]


def build_tract_geodataframe():
    """Join SVI + CEJST tract attributes onto TIGER 2024 tract polygons."""
    import geopandas as gpd
    import pandas as pd

    geo = _load_tiger_tracts()

    svi_rows = _safe_fetch("SVI", fetch_svi_tracts)
    cejst_rows = _safe_fetch("CEJST", fetch_cejst_tracts)

    df = geo.copy()
    if svi_rows:
        svi = pd.DataFrame.from_records(svi_rows).drop_duplicates("GEOID")
        df = df.merge(svi, on="GEOID", how="left")
    if cejst_rows:
        cejst = pd.DataFrame.from_records(cejst_rows).drop_duplicates("GEOID")
        # Report CEJST 2010-vintage tracts that did not match a 2020 polygon.
        unmatched = set(cejst["GEOID"]) - set(df["GEOID"])
        if unmatched:
            print(f"  !! {len(unmatched)} CEJST (2010) tracts had no 2020 TIGER "
                  f"match (dropped)", file=sys.stderr)
        df = df.merge(cejst, on="GEOID", how="left")

    gdf = gpd.GeoDataFrame(df, geometry="geometry", crs="EPSG:4326")
    return gdf


def build_blockgroup_geodataframe():
    """Join HUD LMI attributes onto Westchester block-group polygons."""
    import geopandas as gpd
    import pandas as pd

    geo = _load_blockgroup_geometry()
    hud_rows = _safe_fetch("HUD LMI", fetch_hud_lmi_blockgroups)

    df = geo.copy()
    if hud_rows:
        hud = pd.DataFrame.from_records(hud_rows).drop_duplicates("GEOID")
        df = df.merge(hud, on="GEOID", how="left")
    else:
        df["low_mod_pct"] = float("nan")

    gdf = gpd.GeoDataFrame(df, geometry="geometry", crs="EPSG:4326")
    return gdf


def _safe_fetch(name: str, fn):
    """Run a source fetcher, returning [] (documented) on any network error.

    Honesty rule: an unreachable source produces an empty-but-valid
    contribution and a clear stderr note — never fabricated values.
    """
    try:
        return fn()
    except Exception as exc:  # pragma: no cover - network dependent
        print(f"  !! {name} source FAILED ({type(exc).__name__}: {exc}); "
              f"emitting empty contribution", file=sys.stderr)
        return []


def write_outputs(tracts_gdf, bg_gdf) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    for gdf, pq, gj, label in (
        (tracts_gdf, TRACTS_PARQUET, TRACTS_GEOJSON, "tracts"),
        (bg_gdf, BG_PARQUET, BG_GEOJSON, "block groups"),
    ):
        gdf.to_parquet(pq)
        if gj.exists():
            gj.unlink()
        gdf.to_file(gj, driver="GeoJSON")
        print(f"Wrote {pq.name} + {gj.name} ({len(gdf)} {label})", file=sys.stderr)


# ---------------------------------------------------------------------------
# Tiling
# ---------------------------------------------------------------------------

def _to_wsl_path(p: Path) -> str:
    posix = Path(p).resolve().as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def build_tiles() -> None:
    """Tile the two equity GeoJSONs into one PMTiles with named layers."""
    PMTILES_PATH.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "wsl", "tippecanoe",
        "-zg",
        "--minimum-zoom=8",
        "--maximum-zoom=13",
        "--drop-densest-as-needed",
        "--force",
        "-o", _to_wsl_path(PMTILES_PATH),
        "-L", f"equity_tracts:{_to_wsl_path(TRACTS_GEOJSON)}",
        "-L", f"equity_bg:{_to_wsl_path(BG_GEOJSON)}",
    ]
    run(cmd, check=True)
    print(f"Wrote {PMTILES_PATH} "
          f"({PMTILES_PATH.stat().st_size / 1_000_000:.2f} MB)", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    do_tiles = "--no-tiles" not in argv

    print(f"Fetching equity / justice overlays for Westchester "
          f"({STATE_FIPS}/{COUNTY_FIPS})...", file=sys.stderr)

    tracts_gdf = build_tract_geodataframe()
    bg_gdf = build_blockgroup_geodataframe()
    write_outputs(tracts_gdf, bg_gdf)

    # Summary.
    print("Equity overlay summary:", file=sys.stderr)
    if "svi_overall" in tracts_gdf.columns:
        s = tracts_gdf["svi_overall"].dropna()
        print(f"  SVI overall      n={len(s)}  mean={s.mean():.1f}" if len(s)
              else "  SVI overall      (no data)", file=sys.stderr)
    if "cejst_disadvantaged" in tracts_gdf.columns:
        n = int(tracts_gdf["cejst_disadvantaged"].fillna(False).astype(bool).sum())
        print(f"  CEJST disadvantaged tracts: {n} / {len(tracts_gdf)}",
              file=sys.stderr)
    if "low_mod_pct" in bg_gdf.columns:
        s = bg_gdf["low_mod_pct"].dropna()
        print(f"  HUD low_mod_pct  n={len(s)}  mean={s.mean():.1f}" if len(s)
              else "  HUD low_mod_pct  (no data)", file=sys.stderr)

    if do_tiles:
        build_tiles()
    else:
        print("Skipping PMTiles (--no-tiles).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
