"""Draw a stratified random sample of v6 segments for manual ground-truthing.

Strata are (functional_class x coverage_type). Allocation is proportional to
stratum size with a floor of ``MIN_PER_STRATUM`` per non-empty stratum, capped at
the stratum size. For each sampled segment we record its centroid lat/lon and
build Google Street View + satellite URLs so a human reviewer can eyeball whether
the predicted coverage is real.

Reads:
  - Technical/data/processed/westchester_sidewalk_v6_enriched.parquet

Writes:
  - Technical/data/processed/validation_sample_v6.csv
  - Technical/docs/validation_sample_v6.csv (committed human-facing copy)
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
SRC_PARQUET = PROJECT_ROOT / "Technical/data/processed/westchester_sidewalk_v6_enriched.parquet"
OUT_CSV = PROJECT_ROOT / "Technical/data/processed/validation_sample_v6.csv"
OUT_DOCS_CSV = PROJECT_ROOT / "Technical/docs/validation_sample_v6.csv"

N_SAMPLE = 400
MIN_PER_STRATUM = 5
SEED = 42

OUT_COLS = [
    "road_id", "municipality", "functional_class", "coverage_type",
    "source_tier", "confidence", "centroid_lat", "centroid_lon",
    "streetview_url", "satellite_url",
    "verified_coverage", "reviewer", "notes",
]


def streetview_url(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat:.6f},{lon:.6f}"


def satellite_url(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps/@?api=1&map_action=map&center={lat:.6f},{lon:.6f}&zoom=20&basemap=satellite"


def allocate(strata_sizes: pd.Series, n_total: int, floor: int) -> pd.Series:
    """Proportional allocation with a per-stratum floor, capped at stratum size.

    Returns a Series (same index as ``strata_sizes``) of integer draw counts.
    """
    total = int(strata_sizes.sum())
    if total == 0:
        return strata_sizes.astype(int)
    # Floor first (capped at stratum size), then distribute the remainder by size.
    alloc = strata_sizes.clip(upper=floor).astype(int)
    remaining = n_total - int(alloc.sum())
    if remaining > 0:
        headroom = (strata_sizes - alloc).clip(lower=0)
        if headroom.sum() > 0:
            extra = (headroom / headroom.sum() * remaining).round().astype(int)
            extra = pd.Series(
                [min(e, h) for e, h in zip(extra, headroom)], index=strata_sizes.index
            )
            alloc = alloc + extra
    # If rounding overshot, trim from the largest strata.
    overshoot = int(alloc.sum()) - n_total
    if overshoot > 0:
        for idx in alloc.sort_values(ascending=False).index:
            if overshoot <= 0:
                break
            reducible = min(overshoot, alloc[idx] - min(floor, strata_sizes[idx]))
            if reducible > 0:
                alloc[idx] -= reducible
                overshoot -= reducible
    # If rounding undershot, top up the strata with the most remaining headroom.
    shortfall = n_total - int(alloc.sum())
    while shortfall > 0:
        headroom = (strata_sizes - alloc).clip(lower=0)
        if headroom.sum() == 0:
            break  # sample exhausted population; cannot reach n_total
        idx = headroom.idxmax()
        alloc[idx] += 1
        shortfall -= 1
    return alloc.astype(int)


def build_sample(
    gdf: gpd.GeoDataFrame,
    n_total: int = N_SAMPLE,
    floor: int = MIN_PER_STRATUM,
    seed: int = SEED,
) -> pd.DataFrame:
    """Return a stratified sample DataFrame with the validation output columns."""
    df = gdf.copy()
    df["functional_class"] = df["functional_class"].fillna("unknown")
    df["_stratum"] = df["functional_class"].astype(str) + " | " + df["coverage_type"].astype(str)

    sizes = df.groupby("_stratum").size()
    alloc = allocate(sizes, n_total, floor)

    picks = []
    for stratum, k in alloc.items():
        if k <= 0:
            continue
        sub = df[df["_stratum"] == stratum]
        picks.append(sub.sample(n=int(min(k, len(sub))), random_state=seed))
    sample = gpd.GeoDataFrame(pd.concat(picks), crs=df.crs)

    # Centroids in 4326 for lat/lon (project to 2260 for an accurate centroid).
    cent = sample.to_crs(2260).geometry.centroid.to_crs(4326)
    sample = sample.assign(centroid_lat=cent.y.values, centroid_lon=cent.x.values)
    sample["streetview_url"] = [
        streetview_url(la, lo) for la, lo in zip(sample["centroid_lat"], sample["centroid_lon"])
    ]
    sample["satellite_url"] = [
        satellite_url(la, lo) for la, lo in zip(sample["centroid_lat"], sample["centroid_lon"])
    ]
    for c in ("verified_coverage", "reviewer", "notes"):
        sample[c] = ""

    return pd.DataFrame(sample)[OUT_COLS].reset_index(drop=True)


def main() -> None:
    print(f"Reading {SRC_PARQUET}")
    gdf = gpd.read_parquet(SRC_PARQUET)
    print(f"  {len(gdf):,} segments")

    df = gdf.copy()
    df["functional_class"] = df["functional_class"].fillna("unknown")
    df["_stratum"] = df["functional_class"].astype(str) + " | " + df["coverage_type"].astype(str)
    sizes = df.groupby("_stratum").size()
    alloc = allocate(sizes, N_SAMPLE, MIN_PER_STRATUM)

    print(f"Stratum allocation (N={N_SAMPLE}, floor={MIN_PER_STRATUM}, seed={SEED}):")
    for stratum in sizes.index:
        print(f"  {stratum:<40} pop={sizes[stratum]:>6}  draw={alloc[stratum]:>3}")
    print(f"  {'TOTAL':<40} pop={int(sizes.sum()):>6}  draw={int(alloc.sum()):>3}")

    sample = build_sample(gdf)
    print(f"Drew {len(sample)} rows")

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    OUT_DOCS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sample.to_csv(OUT_CSV, index=False)
    sample.to_csv(OUT_DOCS_CSV, index=False)
    print(f"Wrote {OUT_CSV}")
    print(f"Wrote {OUT_DOCS_CSV}")


if __name__ == "__main__":
    main()
