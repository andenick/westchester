#!/usr/bin/env python3
"""Add per-tract sidewalk-coverage stats to the equity tracts (Task 3.E2).

The public webmap's "Priority (gap x disadvantage)" bivariate view needs a
per-tract measure of sidewalk coverage that is NOT carried on the v6 segment
tiles. This script derives it once, as a small post-processing step on top of
the already-built ``equity_tracts.geojson`` (produced by
``fetch_equity_indices.py``), and re-tiles the equity PMTiles in place.

Method (offline, no network):
  1. Load v6 enriched segments (``westchester_sidewalk_v6_enriched.parquet``),
     which carry ``road_length_ft`` and ``coverage_type``
     (none / one_side / both_sides).
  2. Reduce each segment to a representative interior point and spatially join
     it to the equity tract polygons (point-in-polygon ``within``). Centroids
     are cheap and unambiguous here -- segments are short relative to tracts.
  3. Per tract, compute ``pct_tract_coverage`` = 100 * (length of segments with
     ANY coverage) / (total road length). Tracts with no joined road length
     get NaN.
  4. Bin to a single ``coverage_gap_class`` integer used by the frontend
     bivariate colour matrix:
        0 = well covered     (pct >= COVERAGE_THRESHOLD)
        1 = low coverage     (pct <  COVERAGE_THRESHOLD)
       -1 = unknown          (no road length joined)
     A 50% threshold reads as "fewer than half the road-miles in this tract
     have a sidewalk on at least one side".
  5. Merge ``pct_tract_coverage`` + ``coverage_gap_class`` back onto
     ``equity_tracts.geojson`` / ``.parquet`` and re-tile
     ``overlays-equity.pmtiles`` with the SAME layer names tippecanoe used in
     ``fetch_equity_indices.py`` (``equity_tracts`` + ``equity_bg``).

The bivariate priority axis combines ``coverage_gap_class`` (this script) with
``cejst_disadvantaged`` (already present): the high-priority cell is
"low coverage AND disadvantaged".

Acquisition / derivation date: 2026-05-28
Author: Westchester Sidewalks project, Phase 3 / Task 3.E2

Usage:
    python add_tract_coverage.py             # join + rewrite + re-tile
    python add_tract_coverage.py --no-tiles  # skip the PMTiles step
"""
from __future__ import annotations

import sys
from pathlib import Path
from subprocess import run

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]  # .../Westchester
PROCESSED_DIR = REPO_ROOT / "Technical" / "data" / "processed"
WEBMAP_DATA_DIR = REPO_ROOT / "Technical" / "src" / "webmap" / "public" / "data"

TRACTS_PARQUET = PROCESSED_DIR / "equity_tracts.parquet"
TRACTS_GEOJSON = PROCESSED_DIR / "equity_tracts.geojson"
BG_GEOJSON = PROCESSED_DIR / "equity_blockgroups.geojson"
SEGMENTS_PARQUET = PROCESSED_DIR / "westchester_sidewalk_v6_enriched.parquet"
PMTILES_PATH = WEBMAP_DATA_DIR / "overlays-equity.pmtiles"

# A tract is flagged "low coverage" when fewer than this share of its road-feet
# have a sidewalk on at least one side. 50% is the bivariate gap cut.
COVERAGE_THRESHOLD = 50.0


def compute_tract_coverage(segments, tracts):
    """Return a DataFrame[GEOID, pct_tract_coverage, coverage_gap_class].

    Pure-ish helper (no IO): takes a segments GeoDataFrame with
    ``road_length_ft`` + ``coverage_type`` and a tracts GeoDataFrame with
    ``GEOID`` + polygon geometry, both in any CRS (reprojected to 4326 here).
    """
    import geopandas as gpd
    import numpy as np
    import pandas as pd

    seg = segments.to_crs(4326).copy()
    # Representative interior point keeps the join unambiguous and fast.
    seg["geometry"] = seg.geometry.representative_point()
    seg = seg[["road_length_ft", "coverage_type", "geometry"]]

    tr = tracts.to_crs(4326)[["GEOID", "geometry"]]
    joined = gpd.sjoin(seg, tr, how="inner", predicate="within")

    grp = joined.groupby("GEOID", group_keys=False)
    total = grp["road_length_ft"].sum()
    covered = (
        joined[joined["coverage_type"] != "none"]
        .groupby("GEOID")["road_length_ft"]
        .sum()
        .reindex(total.index)
        .fillna(0.0)
    )
    pct = 100.0 * covered / total.replace(0, np.nan)

    out = pd.DataFrame({"GEOID": total.index, "pct_tract_coverage": pct.values})

    def _bin(p: float) -> int:
        if p is None or (isinstance(p, float) and np.isnan(p)):
            return -1
        return 1 if p < COVERAGE_THRESHOLD else 0

    out["coverage_gap_class"] = out["pct_tract_coverage"].map(_bin).astype(int)
    return out


def _to_wsl_path(p: Path) -> str:
    posix = Path(p).resolve().as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def build_tiles() -> None:
    """Re-tile the two equity GeoJSONs into one PMTiles with named layers.

    Mirrors the tippecanoe invocation in fetch_equity_indices.build_tiles so
    the layer names + zoom envelope stay identical.
    """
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
    import geopandas as gpd

    argv = sys.argv[1:] if argv is None else argv
    do_tiles = "--no-tiles" not in argv

    print("Deriving per-tract sidewalk coverage for the bivariate priority "
          "view...", file=sys.stderr)
    segments = gpd.read_parquet(SEGMENTS_PARQUET)
    tracts = gpd.read_file(TRACTS_GEOJSON)

    cov = compute_tract_coverage(segments, tracts)

    # Drop any prior derivation so re-runs are idempotent.
    tracts = tracts.drop(
        columns=[c for c in ("pct_tract_coverage", "coverage_gap_class")
                 if c in tracts.columns]
    )
    merged = tracts.merge(cov, on="GEOID", how="left")
    # Tracts that joined no road length -> unknown (-1).
    merged["coverage_gap_class"] = (
        merged["coverage_gap_class"].fillna(-1).astype(int)
    )

    n_low = int((merged["coverage_gap_class"] == 1).sum())
    n_priority = int(
        ((merged["coverage_gap_class"] == 1)
         & (merged.get("cejst_disadvantaged").fillna(False).astype(bool))).sum()
    )
    print(f"  tracts: {len(merged)} | low-coverage: {n_low} | "
          f"PRIORITY (low-cov AND disadvantaged): {n_priority}", file=sys.stderr)

    merged.to_parquet(TRACTS_PARQUET)
    if TRACTS_GEOJSON.exists():
        TRACTS_GEOJSON.unlink()
    merged.to_file(TRACTS_GEOJSON, driver="GeoJSON")
    print(f"Wrote {TRACTS_PARQUET.name} + {TRACTS_GEOJSON.name} "
          f"with pct_tract_coverage + coverage_gap_class", file=sys.stderr)

    if do_tiles:
        build_tiles()
    else:
        print("Skipping PMTiles (--no-tiles).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
