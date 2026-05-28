"""Build summary stats for the public webmap from sidewalk data.

Default (v5.3) reads:
  - TAYLOR_DELIVERABLES_v5.3/westchester_sidewalk_v5.3.geojson (EPSG:2260)

With ``--source v6`` reads the municipality-enriched v6 parquet:
  - Technical/data/processed/westchester_sidewalk_v6_enriched.parquet (EPSG:4326)

Both also read:
  - Westchester/Technical/src/webmap/public/data/municipalities.geojson (EPSG:4326)

Writes:
  - Westchester/Technical/src/webmap/public/data/stats.json

The output JSON schema is identical across versions so the frontend stats panel
needs no change; only ``version`` / ``methodology_version`` and the numbers move.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
SRC_GEOJSON = PROJECT_ROOT.parent / "TAYLOR_DELIVERABLES_v5.3" / "westchester_sidewalk_v5.3.geojson"
V6_PARQUET = PROJECT_ROOT / "Technical/data/processed/westchester_sidewalk_v6_enriched.parquet"
MUNI_GEOJSON = PROJECT_ROOT / "Technical/src/webmap/public/data/municipalities.geojson"
OUT_JSON = PROJECT_ROOT / "Technical/src/webmap/public/data/stats.json"

COVERAGE_BUCKETS = ["none", "one_side", "both_sides"]


def main(source: str = "v5.3") -> None:
    if source == "v6":
        version, as_of = "v6", "2026-05-28"
        print(f"Reading {V6_PARQUET}")
        segs = gpd.read_parquet(V6_PARQUET)
    else:
        version, as_of = "v5.3", "2025-11-28"
        print(f"Reading {SRC_GEOJSON}")
        segs = gpd.read_file(SRC_GEOJSON)
    print(f"  {len(segs):,} segments, CRS={segs.crs}")

    # Reproject to 2260 (NY State Plane US ft) for length math; 4326 for joins
    segs_proj = segs.to_crs(2260) if segs.crs.to_epsg() != 2260 else segs

    # Use the source's road_length_ft if present and trustworthy, else recompute
    if "road_length_ft" in segs_proj.columns:
        segs_proj["_len_ft"] = segs_proj["road_length_ft"]
    else:
        segs_proj["_len_ft"] = segs_proj.geometry.length

    total_segments = int(len(segs_proj))
    total_ft = float(segs_proj["_len_ft"].sum())
    total_mi = total_ft / 5280.0

    # County-wide breakdown
    by_class = {}
    for klass in COVERAGE_BUCKETS:
        mask = segs_proj["coverage_type"] == klass
        seg_n = int(mask.sum())
        mi = float(segs_proj.loc[mask, "_len_ft"].sum()) / 5280.0
        by_class[klass] = {
            "segments": seg_n,
            "segments_pct": (seg_n / total_segments * 100.0) if total_segments else 0.0,
            "miles": round(mi, 2),
            "miles_pct": (mi / total_mi * 100.0) if total_mi else 0.0,
        }

    # Per-municipality breakdown via spatial join (representative_point on segments)
    print(f"Reading {MUNI_GEOJSON}")
    munis = gpd.read_file(MUNI_GEOJSON)
    if munis.crs.to_epsg() != 4326:
        munis = munis.to_crs(4326)
    munis_proj = munis.to_crs(2260)

    # Use representative points (cheap, avoids splitting segments across munis)
    seg_points = segs_proj.copy()
    seg_points.geometry = seg_points.geometry.representative_point()
    joined = gpd.sjoin(seg_points, munis_proj[["name", "geometry"]], how="left", predicate="within")

    # Per-muni aggregation
    per_muni = []
    for muni_name, sub in joined.groupby("name", dropna=True):
        n = int(len(sub))
        muni_total_ft = float(sub["_len_ft"].sum())
        muni_total_mi = muni_total_ft / 5280.0
        cls_split = {}
        for klass in COVERAGE_BUCKETS:
            mask = sub["coverage_type"] == klass
            cls_split[klass] = {
                "segments": int(mask.sum()),
                "miles": round(float(sub.loc[mask, "_len_ft"].sum()) / 5280.0, 2),
            }
        # Headline coverage: percent of miles with sidewalk on at least one side
        miles_any = (cls_split["one_side"]["miles"] + cls_split["both_sides"]["miles"])
        pct_any = (miles_any / muni_total_mi * 100.0) if muni_total_mi else 0.0
        per_muni.append({
            "name": str(muni_name),
            "segments": n,
            "miles": round(muni_total_mi, 2),
            "pct_any_coverage": round(pct_any, 2),
            "by_class": cls_split,
        })
    per_muni.sort(key=lambda d: d["pct_any_coverage"])  # worst first — most planning-actionable

    # Build output
    miles_any = by_class["one_side"]["miles"] + by_class["both_sides"]["miles"]
    pct_any = (miles_any / total_mi * 100.0) if total_mi else 0.0

    stats = {
        "as_of": as_of,
        "version": version,
        "methodology_version": version,
        "totals": {
            "segments": total_segments,
            "miles": round(total_mi, 2),
            "pct_any_coverage": round(pct_any, 2),
        },
        "by_class": by_class,
        "by_municipality": per_muni,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with OUT_JSON.open("w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=2)
    print(f"Wrote {OUT_JSON} ({OUT_JSON.stat().st_size / 1024:.1f} KB)")
    print(f"County: {total_mi:,.1f} mi total, {pct_any:.1f}% with sidewalk on at least one side")
    print(f"Per-muni rows: {len(per_muni)}")


if __name__ == "__main__":
    src = "v5.3"
    if "--source" in sys.argv:
        src = sys.argv[sys.argv.index("--source") + 1]
    main(source=src)
