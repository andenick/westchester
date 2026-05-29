"""Build small JSON artifacts the public web map fetches for the gap-analysis UI.

Two outputs are written into ``Technical/src/webmap/public/data/``:

  (1) ``gap_rates.json``      — copied verbatim from ``data/processed/`` so the
      stats panel can read the school / Metro-North gap-rate headlines.
  (2) ``analysis_summary.json`` — a tiny derived summary (connectivity headline +
      a between-municipality Theil index of sidewalk coverage). The connectivity
      numbers (``n_islands``, ``largest_island_pct``, ``total_sidewalk_miles``)
      are recomputed from ``islands.geojson`` so we do NOT have to re-run the full
      pandana network pipeline. The Theil index is computed over
      ``stats.json``'s per-municipality ``pct_any_coverage``.

This is intentionally dependency-light (stdlib + the GeoJSON/JSON already on
disk) so it can be re-run cheaply after either upstream artifact changes.
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

# File lives at Westchester/Technical/src/etl/build_analysis_summary.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROCESSED = PROJECT_ROOT / "Technical" / "data" / "processed"
WEBMAP_DATA = PROJECT_ROOT / "Technical" / "src" / "webmap" / "public" / "data"


def islands_summary(islands_geojson: Path) -> dict:
    """Connectivity headline from islands.geojson (one feature per sidewalk edge,
    each carrying its island_id + island_miles)."""
    data = json.loads(islands_geojson.read_text(encoding="utf-8"))
    # island_id -> island_miles (constant per island; first wins).
    by_island: dict[int, float] = {}
    for feat in data.get("features", []):
        props = feat.get("properties", {})
        iid = props.get("island_id")
        miles = props.get("island_miles")
        if iid is None or miles is None:
            continue
        by_island.setdefault(int(iid), float(miles))
    total = sum(by_island.values())
    largest = max(by_island.values()) if by_island else 0.0
    return {
        "n_islands": len(by_island),
        "total_sidewalk_miles": round(total, 2),
        "largest_island_miles": round(largest, 2),
        "largest_island_pct": round(100.0 * largest / total, 2) if total else 0.0,
    }


def theil_index(values: list[float]) -> float:
    """Theil's T inequality index over a list of non-negative values.

    T = (1/N) * sum( (x_i / mean) * ln(x_i / mean) ), with the x_i*ln(x_i) term
    treated as 0 when x_i == 0 (the limit). Higher = more unequal. Here x_i is a
    municipality's percent of road-miles with sidewalk on >=1 side, so the index
    measures how unevenly sidewalk coverage is distributed across municipalities.
    """
    vals = [v for v in values if v is not None]
    n = len(vals)
    if n == 0:
        return 0.0
    mean = sum(vals) / n
    if mean <= 0:
        return 0.0
    total = 0.0
    for x in vals:
        if x > 0:
            r = x / mean
            total += r * math.log(r)
    return total / n


def main() -> int:
    WEBMAP_DATA.mkdir(parents=True, exist_ok=True)

    # (1) Copy gap_rates.json into the web map's public data dir.
    src_gap = PROCESSED / "gap_rates.json"
    if src_gap.exists():
        shutil.copyfile(src_gap, WEBMAP_DATA / "gap_rates.json")
        print(f"copied {src_gap.name} -> public/data/")
    else:
        print(f"WARN: {src_gap} not found; skipping copy")

    # (2) Build analysis_summary.json.
    summary: dict = {}
    islands_gj = PROCESSED / "islands.geojson"
    if islands_gj.exists():
        summary["connectivity"] = islands_summary(islands_gj)
        print(f"connectivity: {summary['connectivity']}")
    else:
        print(f"WARN: {islands_gj} not found; connectivity omitted")

    stats_path = WEBMAP_DATA / "stats.json"
    if stats_path.exists():
        stats = json.loads(stats_path.read_text(encoding="utf-8"))
        munis = stats.get("by_municipality", [])
        cov = [m.get("pct_any_coverage", 0.0) for m in munis]
        summary["disparity"] = {
            "metric": "theil_t",
            "value": round(theil_index(cov), 4),
            "n_municipalities": len(cov),
            "explainer": (
                "Theil T of sidewalk coverage (% road-miles with sidewalk on "
                ">=1 side) across municipalities; higher = more unequal "
                "distribution of sidewalks between municipalities."
            ),
        }
        print(f"disparity: {summary['disparity']}")
    else:
        print(f"WARN: {stats_path} not found; disparity omitted")

    out = WEBMAP_DATA / "analysis_summary.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
