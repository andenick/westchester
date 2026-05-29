"""Spatial-join the Westchester municipality name onto each v6 sidewalk segment.

For every segment we take its representative point (guaranteed to lie on the
geometry) and test which municipality polygon contains it. Segments whose point
falls outside every polygon (e.g. along the NYC border) get ``municipality=None``.

Reads:
  - Technical/data/processed/westchester_sidewalk_v6.parquet (EPSG:4326)
  - Technical/src/webmap/public/data/municipalities.geojson (EPSG:4326)

Writes:
  - Technical/data/processed/westchester_sidewalk_v6_enriched.geojson
  - Technical/data/processed/westchester_sidewalk_v6_enriched.parquet
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
SRC_PARQUET = PROJECT_ROOT / "Technical/data/processed/westchester_sidewalk_v6.parquet"
MUNI_GEOJSON = PROJECT_ROOT / "Technical/src/webmap/public/data/municipalities.geojson"
OUT_GEOJSON = PROJECT_ROOT / "Technical/data/processed/westchester_sidewalk_v6_enriched.geojson"
OUT_PARQUET = PROJECT_ROOT / "Technical/data/processed/westchester_sidewalk_v6_enriched.parquet"

# Work in NY State Plane (EPSG:2260, US ft) for the join — planar containment is
# more robust than geographic and matches build_stats's convention.
WORK_CRS = 2260


def join_municipality(
    segments: gpd.GeoDataFrame,
    munis: gpd.GeoDataFrame,
    muni_name_col: str = "name",
) -> gpd.GeoDataFrame:
    """Return ``segments`` with a ``municipality`` column added.

    Uses each segment's representative point and a ``within`` predicate so a
    segment is assigned to exactly one municipality (or ``None`` if outside all).
    """
    seg_work = segments.to_crs(WORK_CRS) if segments.crs and segments.crs.to_epsg() != WORK_CRS else segments
    muni_work = munis.to_crs(WORK_CRS) if munis.crs and munis.crs.to_epsg() != WORK_CRS else munis

    points = seg_work.copy()
    points["geometry"] = points.geometry.representative_point()

    joined = gpd.sjoin(
        points,
        muni_work[[muni_name_col, "geometry"]],
        how="left",
        predicate="within",
    )
    # A point on a shared boundary could match >1 polygon -> keep the first.
    joined = joined[~joined.index.duplicated(keep="first")]

    out = segments.copy()
    out["municipality"] = joined[muni_name_col].reindex(out.index).values
    return out


def main() -> None:
    print(f"Reading {SRC_PARQUET}")
    segs = gpd.read_parquet(SRC_PARQUET)
    print(f"  {len(segs):,} segments, CRS={segs.crs.to_epsg()}")

    print(f"Reading {MUNI_GEOJSON}")
    munis = gpd.read_file(MUNI_GEOJSON)
    if munis.crs.to_epsg() != 4326:
        munis = munis.to_crs(4326)

    enriched = join_municipality(segs, munis)

    n_matched = int(enriched["municipality"].notna().sum())
    n_null = int(enriched["municipality"].isna().sum())
    print(f"  matched {n_matched:,} segments; {n_null:,} outside all polygons (NYC border/etc.)")
    print("  top municipalities:")
    print(enriched["municipality"].value_counts(dropna=False).head(10).to_string())

    OUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    enriched.to_parquet(OUT_PARQUET)
    enriched.to_file(OUT_GEOJSON, driver="GeoJSON")
    print(f"Wrote {OUT_PARQUET}")
    print(f"Wrote {OUT_GEOJSON} ({OUT_GEOJSON.stat().st_size / 1_000_000:.1f} MB)")


if __name__ == "__main__":
    main()
