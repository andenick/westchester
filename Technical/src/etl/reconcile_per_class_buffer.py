"""v6 sidewalk coverage: authoritative polygons + per-functional-class buffer.

Methodology (supersedes v5.3 uniform-buffer inference):
  1. Road segments come from the v5.3 GeoJSON (60,626 segments, ~20m each, with road_id).
  2. PRIMARY truth = Westchester authoritative sidewalk POLYGONS (77,558).
     A segment SIDE (left/right) is "covered" if authoritative sidewalk polygon
     area intersects the per-side offset buffer of that segment.
  3. Per-functional-class buffer width (replaces v5.3 uniform 35m):
       local/residential : 15 m
       collector/tertiary : 25 m
       arterial/secondary+: 35 m
     (functional class from OSM highway tag, nearest-join; fallback uniform 25m.)
  4. SUPPLEMENT: where authoritative gives no coverage on a side, check OSM
     standalone footway=sidewalk lines within the same buffer -> source_tier='osm'.
  5. Emit per segment: has_left, has_right, coverage_type (none/one_side/both_sides),
     source_tier, confidence (authoritative=high, osm=medium, none=n/a).

Side-of-road simplification (documented): rather than fragile, globally-consistent
left/right labelling on curvy segments, each segment is offset to BOTH sides via
``LineString.offset_curve(+d)`` / ``offset_curve(-d)``; each offset line is buffered
into a thin test polygon and tested independently. ``has_left``/``has_right`` are the
two side booleans (offset-sign A / offset-sign B, NOT a guaranteed cardinal left/right),
and ``n_sides_covered`` in {0,1,2} drives the headline coverage_type. The headline
metrics only require "how many sides covered (0/1/2)", which this delivers robustly.

Inputs:  Technical/data/processed/{sidewalk_authoritative_westchester,sidewalk_osm_tags}.parquet
         TAYLOR_DELIVERABLES_v5.3/westchester_sidewalk_v5.3.geojson  (road segments)
Outputs: Technical/data/processed/westchester_sidewalk_v6.parquet
         Technical/data/processed/westchester_sidewalk_v6.geojson  (for tiling)
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString
from shapely.strtree import STRtree

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
PROCESSED = PROJECT_ROOT / "Technical/data/processed"
AUTH_PATH = PROCESSED / "sidewalk_authoritative_westchester.parquet"
OSM_PATH = PROCESSED / "sidewalk_osm_tags.parquet"
# Complete OSM vehicular highway network (functional-class source, Task 2.5b).
HIGHWAYS_PATH = PROCESSED / "osm_highways.parquet"
V53_PATH = (
    PROJECT_ROOT.parent
    / "TAYLOR_DELIVERABLES_v5.3/westchester_sidewalk_v5.3.geojson"
)
OUT_PARQUET = PROCESSED / "westchester_sidewalk_v6.parquet"
OUT_GEOJSON = PROCESSED / "westchester_sidewalk_v6.geojson"

WORK_CRS = 2260  # NY State Plane Long Island, US survey feet

M_TO_FT = 1.0 / 0.3048

# Per-class buffer widths (metres -> feet).
LOCAL_FT = 15 * M_TO_FT       # ~49.2 ft
COLLECTOR_FT = 25 * M_TO_FT   # ~82.0 ft
ARTERIAL_FT = 35 * M_TO_FT    # ~114.8 ft
FALLBACK_FT = COLLECTOR_FT    # unknown -> 25 m

# OSM ``highway`` value -> buffer tier. Tiers from plan §7 (15/25/35 m).
_LOCAL = {"residential", "living_street", "road", "local"}
_COLLECTOR = {"tertiary", "tertiary_link", "unclassified", "collector"}
_ARTERIAL = {
    "motorway", "motorway_link", "trunk", "trunk_link",
    "primary", "primary_link", "secondary", "secondary_link", "arterial",
}


def osm_highway_to_tier(functional_class: str | None) -> str:
    """Map an OSM ``highway`` value to a buffer tier name.

    arterial (35 m): motorway[_link], trunk[_link], primary[_link], secondary[_link]
    collector (25 m): tertiary[_link], unclassified
    local (15 m): residential, living_street, road
    fallback (25 m): anything else / None
    """
    if functional_class is None:
        return "fallback"
    fc = str(functional_class).strip().lower()
    if fc in _ARTERIAL:
        return "arterial"
    if fc in _COLLECTOR:
        return "collector"
    if fc in _LOCAL:
        return "local"
    return "fallback"

# A side counts as covered if a sidewalk feature lies within the per-class buffer
# distance of the road centreline AND on the relevant side. Each side is tested
# with a FULL one-sided buffer (the whole strip from centreline out to ``dist``),
# so a sidewalk anywhere within that strip registers, not only at the exact offset.


_TIER_FT = {
    "arterial": ARTERIAL_FT,
    "collector": COLLECTOR_FT,
    "local": LOCAL_FT,
    "fallback": FALLBACK_FT,
}


def buffer_ft_for_class(functional_class: str | None) -> float:
    """Per-functional-class buffer half-distance in feet (offset distance)."""
    return _TIER_FT[osm_highway_to_tier(functional_class)]


def derive_coverage_type(n_sides: int) -> str:
    """Map number of covered sides (0/1/2) to a coverage_type label."""
    if n_sides <= 0:
        return "none"
    if n_sides == 1:
        return "one_side"
    return "both_sides"


def _side_test_polys(line: LineString, dist: float):
    """Return (side_a_poly, side_b_poly) one-sided buffer strips for each side.

    ``buffer(+dist, single_sided=True)`` covers the strip from the centreline out
    to ``dist`` on one side; ``-dist`` covers the opposite side. A sidewalk feature
    anywhere within a strip marks that side as covered. Falls back to a symmetric
    half-buffer split via ``offset_curve`` if single-sided buffering degenerates.
    """
    side_a = line.buffer(dist, single_sided=True)
    side_b = line.buffer(-dist, single_sided=True)
    if side_a is None or side_a.is_empty or side_b is None or side_b.is_empty:
        # robustness fallback: offset the line and buffer it by dist
        try:
            oa = line.offset_curve(dist)
            ob = line.offset_curve(-dist)
            side_a = oa.buffer(dist) if oa is not None and not oa.is_empty else line.buffer(dist)
            side_b = ob.buffer(dist) if ob is not None and not ob.is_empty else line.buffer(dist)
        except Exception:  # pragma: no cover
            side_a = side_b = line.buffer(dist)
    return side_a, side_b


def _covered_by_tree(poly, tree: STRtree | None) -> bool:
    """True if any geometry in the STRtree intersects ``poly``."""
    if tree is None or poly is None or poly.is_empty:
        return False
    idx = tree.query(poly, predicate="intersects")
    return len(idx) > 0


def compute_coverage(
    roads: gpd.GeoDataFrame,
    authoritative: gpd.GeoDataFrame | None,
    osm_lines: gpd.GeoDataFrame | None,
) -> gpd.GeoDataFrame:
    """Compute v6 per-segment coverage.

    ``roads`` must carry columns ``road_id`` and ``functional_class`` and be in a
    projected CRS (US feet). ``authoritative`` are sidewalk polygons; ``osm_lines``
    are supplemental standalone footway lines (may be None/empty). All inputs are
    reprojected to the roads CRS.
    """
    work_crs = roads.crs
    auth_tree = None
    if authoritative is not None and len(authoritative) > 0:
        auth_g = authoritative.to_crs(work_crs) if authoritative.crs != work_crs else authoritative
        auth_tree = STRtree(list(auth_g.geometry.values))
    osm_tree = None
    if osm_lines is not None and len(osm_lines) > 0:
        osm_g = osm_lines.to_crs(work_crs) if osm_lines.crs != work_crs else osm_lines
        osm_tree = STRtree(list(osm_g.geometry.values))

    has_left = np.zeros(len(roads), dtype=bool)
    has_right = np.zeros(len(roads), dtype=bool)
    src_left = np.array(["none"] * len(roads), dtype=object)
    src_right = np.array(["none"] * len(roads), dtype=object)
    buffer_ft = np.zeros(len(roads), dtype=float)

    geoms = roads.geometry.values
    classes = roads["functional_class"].values

    for i, (geom, fc) in enumerate(zip(geoms, classes)):
        dist = buffer_ft_for_class(fc)
        buffer_ft[i] = dist
        if geom is None or geom.is_empty:
            continue
        line = geom
        # Flatten potential MultiLineString to its longest part for offsetting.
        if line.geom_type == "MultiLineString":
            line = max(line.geoms, key=lambda g: g.length)
        if line.geom_type != "LineString" or line.length == 0:
            continue
        side_a, side_b = _side_test_polys(line, dist)

        # PRIMARY: authoritative polygons.
        a_auth = _covered_by_tree(side_a, auth_tree)
        b_auth = _covered_by_tree(side_b, auth_tree)
        a_cov, b_cov = a_auth, b_auth
        sa, sb = ("authoritative" if a_auth else "none"), ("authoritative" if b_auth else "none")

        # SUPPLEMENT: OSM only where authoritative is absent on that side.
        if not a_cov and _covered_by_tree(side_a, osm_tree):
            a_cov, sa = True, "osm"
        if not b_cov and _covered_by_tree(side_b, osm_tree):
            b_cov, sb = True, "osm"

        has_left[i] = a_cov
        has_right[i] = b_cov
        src_left[i] = sa
        src_right[i] = sb

    n_sides = has_left.astype(int) + has_right.astype(int)
    coverage_type = np.array([derive_coverage_type(int(n)) for n in n_sides], dtype=object)

    # Best contributing source tier across both sides.
    def _best_tier(sl: str, sr: str) -> str:
        tiers = {sl, sr}
        if "authoritative" in tiers:
            return "authoritative"
        if "osm" in tiers:
            return "osm"
        return "none"

    source_tier = np.array([_best_tier(l, r) for l, r in zip(src_left, src_right)], dtype=object)
    confidence = np.array(
        [{"authoritative": "high", "osm": "medium", "none": "none"}[t] for t in source_tier],
        dtype=object,
    )

    out = roads.copy()
    out["has_left"] = has_left
    out["has_right"] = has_right
    out["n_sides_covered"] = n_sides
    out["coverage_type"] = coverage_type
    out["source_tier"] = source_tier
    out["source_tier_left"] = src_left
    out["source_tier_right"] = src_right
    out["confidence"] = confidence
    out["buffer_ft"] = buffer_ft
    return out


def _assign_functional_class(
    roads_ft: gpd.GeoDataFrame, osm_centerlines: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    """Nearest-join OSM ``highway`` class onto road segments (in roads CRS)."""
    cl = osm_centerlines.to_crs(roads_ft.crs)
    cl = cl[["highway", "geometry"]].copy()
    # Match each segment to the nearest classified OSM highway within 100 ft.
    # v5.3 road segments and the OSM highway network do not perfectly overlap,
    # so a generous tolerance is used to maximise the per-class match rate.
    joined = gpd.sjoin_nearest(
        roads_ft, cl, how="left", max_distance=100.0, distance_col="_classdist"
    )
    # sjoin_nearest can duplicate rows on ties; keep the closest per segment.
    joined = joined.sort_values("_classdist").drop_duplicates(subset=roads_ft.index.name or "index", keep="first") \
        if roads_ft.index.name else joined[~joined.index.duplicated(keep="first")]
    out = roads_ft.copy()
    out["functional_class"] = joined["highway"].reindex(out.index)
    return out


def main() -> None:
    print("Loading inputs ...")
    roads = gpd.read_file(str(V53_PATH))
    print(f"  v5.3 road segments: {len(roads):,} (CRS {roads.crs.to_epsg()})")
    # carry old coverage for comparison, then drop v5.3 result columns
    roads = roads.rename(columns={"coverage_type": "coverage_type_v53"})
    roads = roads[["road_id", "road_length_ft", "coverage_type_v53", "geometry"]].copy()
    # force 2D
    roads["geometry"] = roads.geometry.force_2d() if hasattr(roads.geometry, "force_2d") else roads.geometry
    roads_ft = roads.to_crs(WORK_CRS) if roads.crs is None or roads.crs.to_epsg() != WORK_CRS else roads

    auth = gpd.read_parquet(AUTH_PATH)
    print(f"  authoritative polygons: {len(auth):,}")

    # Functional class now comes from the COMPLETE OSM highway network
    # (Task 2.5b), not the sparse sidewalk-tagged centerlines. Vehicular roads
    # align with the v5.3 road segments, so the nearest-join matches the large
    # majority of segments instead of the prior ~12%.
    if not HIGHWAYS_PATH.exists():
        raise FileNotFoundError(
            f"{HIGHWAYS_PATH} not found. Run `python -m src.etl.fetch_osm_highways` first."
        )
    highways = gpd.read_parquet(HIGHWAYS_PATH)
    print(f"  osm highway network (for class): {len(highways):,} ways")

    # Standalone footway=sidewalk lines remain the OSM supplement tier.
    osm = gpd.read_parquet(OSM_PATH)
    standalone = osm[osm["is_standalone"] == True].copy()  # noqa: E712
    print(f"  standalone footways (supplement): {len(standalone):,}")

    print("Assigning functional class via nearest OSM highway join (100ft) ...")
    roads_ft = _assign_functional_class(roads_ft, highways)
    n_classed = roads_ft["functional_class"].notna().sum()
    print(f"  classed {n_classed:,}/{len(roads_ft):,} segments "
          f"({100*n_classed/len(roads_ft):.1f}%); unmatched -> fallback 25m buffer")
    print("  class distribution:",
          roads_ft["functional_class"].value_counts(dropna=False).head(15).to_dict())
    tiers = roads_ft["functional_class"].map(osm_highway_to_tier)
    print("  tier distribution:", tiers.value_counts(dropna=False).to_dict())

    print("Computing coverage (authoritative primary + OSM supplement) ...")
    result = compute_coverage(roads_ft, auth, standalone)

    # finalize schema, reproject to 4326
    keep = [
        "road_id", "road_length_ft", "functional_class", "buffer_ft",
        "has_left", "has_right", "n_sides_covered", "coverage_type",
        "source_tier", "source_tier_left", "source_tier_right", "confidence",
        "coverage_type_v53", "geometry",
    ]
    result = result[keep].to_crs(4326)

    PROCESSED.mkdir(parents=True, exist_ok=True)
    result.to_parquet(OUT_PARQUET, compression="zstd")
    result.to_file(OUT_GEOJSON, driver="GeoJSON")
    print(f"Wrote {OUT_PARQUET.name} and {OUT_GEOJSON.name}")

    _print_comparison(result)


def _print_comparison(result: gpd.GeoDataFrame) -> None:
    """Print v6 vs v5.3 coverage distribution by segment count and road-miles."""
    miles = result["road_length_ft"] / 5280.0
    order = ["none", "one_side", "both_sides"]

    def dist(col: str) -> pd.DataFrame:
        seg = result.groupby(col).size().reindex(order, fill_value=0)
        mi = miles.groupby(result[col]).sum().reindex(order, fill_value=0)
        return pd.DataFrame({
            "segments": seg,
            "seg_pct": 100 * seg / seg.sum(),
            "miles": mi,
            "mile_pct": 100 * mi / mi.sum(),
        })

    v6 = dist("coverage_type")
    v53 = dist("coverage_type_v53")

    print("\n" + "=" * 64)
    print("v6 vs v5.3 coverage comparison")
    print("=" * 64)
    print("\nv6 (authoritative polygons + per-class buffer):")
    print(v6.round(2).to_string())
    print("\nv5.3 (uniform 35m buffer vs inferred lines):")
    print(v53.round(2).to_string())

    def ge1(d: pd.DataFrame) -> tuple[float, float]:
        return (d.loc["one_side", "mile_pct"] + d.loc["both_sides", "mile_pct"],
                d.loc["both_sides", "mile_pct"])

    v6_any, v6_both = ge1(v6)
    v53_any, v53_both = ge1(v53)
    print("\n--- headline (% of road-miles) ---")
    print(f"  >=1 side : v6 {v6_any:.2f}%  vs  v5.3 {v53_any:.2f}%  (delta {v6_any - v53_any:+.2f} pp)")
    print(f"  both     : v6 {v6_both:.2f}%  vs  v5.3 {v53_both:.2f}%  (delta {v6_both - v53_both:+.2f} pp)")
    print(f"  one side : v6 {v6.loc['one_side','mile_pct']:.2f}%  vs  v5.3 {v53.loc['one_side','mile_pct']:.2f}%")
    print(f"  none     : v6 {v6.loc['none','mile_pct']:.2f}%  vs  v5.3 {v53.loc['none','mile_pct']:.2f}%")
    print("  source mix:", result["source_tier"].value_counts().to_dict())


if __name__ == "__main__":
    main()
