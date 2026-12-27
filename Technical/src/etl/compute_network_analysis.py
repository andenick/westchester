#!/usr/bin/env python3
"""Network-analysis ETL for the sidewalk web-map (Phase 4 / Task 4.A).

Mirrors DVRPC's ``network-routing`` (which is Pandana-based) but is built on
**networkx** + shapely. Rationale / engine note:

    Pandana *does* import cleanly in the project venv (a cp313 wheel builds), but
    every quantity this task needs maps directly and legibly onto networkx
    primitives — ``connected_components`` for islands and
    ``single_source_dijkstra_path_length(cutoff=...)`` for walksheds — at a scale
    (tens of thousands of edges) where networkx is plenty fast. We therefore use
    networkx as the graph engine; pandana is recorded as available but unused.
    To swap engines later, only the graph-build / shortest-path helpers change.

Four products:

  (b) Islands of connectivity  -> ``islands.geojson``
        Sidewalk edges tagged with island_id + island_miles (largest connected
        component is the "connectivity headline").
  (c) Walksheds for Metro-North -> ``walksheds.geojson``
        Per station: a 1-mile network walkshed on the sidewalk graph and on the
        street graph; sidewalk_score = sidewalk_walkshed_area / street_walkshed_area.
  (d) Gap-rates near destinations -> ``gap_rates.json``
        For schools + Metro-North, share of road-feet lacking sidewalks within
        0.25 mi and 0.5 mi straight-line buffers.
  (e) Per-segment gap ratio    -> ``segment_gap_ratio.parquet``
        gap_ratio = n_sides_covered / 2 (0, 0.5, 1.0) + 3-class label.

Lengths/areas are computed in EPSG:2260 (NY State Plane East, US feet). Outputs
are written in EPSG:4326 for the web map. islands + walksheds are tiled into
``overlays-analysis.pmtiles`` (layers ``islands``, ``walksheds``).

Usage:
    python -m src.etl.compute_network_analysis            # full ETL + tiles
    python -m src.etl.compute_network_analysis --no-tiles
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from subprocess import run

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import unary_union

# Repo paths. File lives at Westchester/Technical/src/etl/compute_network_analysis.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]  # .../Westchester
PROCESSED = PROJECT_ROOT / "Technical" / "data" / "processed"
WEBMAP_DATA = PROJECT_ROOT / "Technical" / "src" / "webmap" / "public" / "data"
PMTILES_OUT = WEBMAP_DATA / "overlays-analysis.pmtiles"

# Projected CRS for lengths/areas in US survey feet (NY State Plane East, NAD83).
FEET_CRS = "EPSG:2260"

FT_PER_MILE = 5280.0
WALKSHED_CUTOFF_FT = 5280.0     # 1 mile network distance
SNAP_TOL_FT = 25.0             # endpoint snapping tolerance
NODE_ROUND = 1                 # round node coords to this many decimal places (ft)


# =============================================================================
# Pure, unit-tested helpers (no IO, no big data)
# =============================================================================

def _node_key(x: float, y: float, snap_tol: float) -> tuple[float, float]:
    """Quantise a coordinate to a snapping grid so near-coincident endpoints
    collapse onto a shared node.

    Snapping is done by rounding to the nearest ``snap_tol`` multiple. Two points
    within ~``snap_tol`` of each other land on the same grid cell and become the
    same node. This is an O(1) approximation of a tolerance join — good enough at
    25 ft for street/sidewalk endpoint stitching.
    """
    gx = round(x / snap_tol) * snap_tol if snap_tol > 0 else x
    gy = round(y / snap_tol) * snap_tol if snap_tol > 0 else y
    return (round(gx, 6), round(gy, 6))


def build_graph_from_lines(lines, snap_tol: float = SNAP_TOL_FT) -> nx.Graph:
    """Build a networkx graph from an iterable of (projected, feet) LineStrings.

    Nodes are snapped line endpoints; each line contributes one edge weighted by
    its geometric length under attribute ``length``. The original LineString is
    stored on the edge as ``geom`` for later GeoJSON export. Self-loops (an edge
    whose two endpoints snap together) are kept as zero-length nodes but not as
    traversable edges — they would not connect anything.
    """
    g = nx.Graph()
    for line in lines:
        if line is None or line.is_empty:
            continue
        coords = list(line.coords)
        if len(coords) < 2:
            continue
        (x0, y0), (x1, y1) = coords[0][:2], coords[-1][:2]
        u = _node_key(x0, y0, snap_tol)
        v = _node_key(x1, y1, snap_tol)
        length = float(line.length)
        if u == v:
            # Degenerate / looping segment: register the node, skip the edge.
            g.add_node(u)
            continue
        # If multiple lines share an endpoint pair, sum nothing — keep the first
        # geometry but accumulate length only once per distinct edge (a parallel
        # second line would otherwise be hidden; we keep min length for routing).
        if g.has_edge(u, v):
            if length < g[u][v]["length"]:
                g[u][v]["length"] = length
                g[u][v]["geom"] = line
        else:
            g.add_edge(u, v, length=length, geom=line)
    return g


def compute_islands(g: nx.Graph) -> tuple[dict, dict]:
    """Assign an island_id to every edge and total each island's length.

    Returns ``(edge_island, island_len)`` where:
      * ``edge_island`` maps the frozenset/edge key ``(u, v)`` -> island_id (int)
      * ``island_len`` maps island_id -> total edge length (same units as input)

    Islands are the connected components of ``g``; island_id is a stable integer
    assigned in descending size order (id 0 = largest component) so the frontend
    can colour the biggest network distinctly.
    """
    comps = list(nx.connected_components(g))
    # Sort components by total edge length (descending) for stable ids.
    comp_lengths = []
    for nodes in comps:
        sub = g.subgraph(nodes)
        total = math.fsum(d["length"] for _, _, d in sub.edges(data=True))
        comp_lengths.append((total, nodes))
    comp_lengths.sort(key=lambda t: (-t[0], min(t[1])))

    edge_island: dict = {}
    island_len: dict = {}
    for island_id, (total, nodes) in enumerate(comp_lengths):
        sub = g.subgraph(nodes)
        n_edges = 0
        for u, v in sub.edges():
            edge_island[(u, v)] = island_id
            n_edges += 1
        if n_edges:  # only count components that actually have edges
            island_len[island_id] = total
    return edge_island, island_len


def gap_rate_in_buffer(lengths, coverage_types):
    """Gap rate = sum(length where coverage_type == 'none') / sum(length).

    ``lengths`` and ``coverage_types`` are parallel sequences for the segments
    that fall inside a buffer. Returns a float in [0, 1], or ``None`` if there are
    no segments (undefined, not a divide-by-zero).
    """
    total = gap = 0.0
    for value, label in zip(lengths, coverage_types, strict=True):
        length = float(value)
        if not math.isfinite(length) or length < 0:
            raise ValueError("Road length must be finite and non-negative")
        if label not in {"none", "one_side", "both_sides"}:
            raise ValueError("Unknown coverage type")
        total += length
        if label == "none":
            gap += length
    return gap / total if total else None


def _hull_area(nodes) -> float:
    """Convex-hull area (projected units squared) of a set of (x, y) nodes.

    Returns 0.0 if fewer than 3 distinct points or the hull is degenerate
    (collinear -> a line or point has zero area).
    """
    pts = list({(round(x, 6), round(y, 6)) for x, y in nodes})
    if len(pts) < 3:
        return 0.0
    hull = MultiPoint([Point(x, y) for x, y in pts]).convex_hull
    return float(getattr(hull, "area", 0.0))


def sidewalk_score(sidewalk_nodes, street_nodes):
    """DVRPC-style sidewalk score: sidewalk walkshed area / street walkshed area.

    Both arguments are sequences of reachable (x, y) node coordinates in a
    projected CRS. The score is clamped to [0, 1] (a sidewalk walkshed should not
    exceed the street walkshed; tiny overruns from snapping are clamped). Returns
    ``None`` when the street hull has no area (undefined ratio).
    """
    street_area = _hull_area(street_nodes)
    if street_area <= 0:
        return None
    sw_area = _hull_area(sidewalk_nodes)
    score = sw_area / street_area
    return max(0.0, min(1.0, score))


def snap_point_to_graph(g: nx.Graph, point: Point):
    """Return the graph node nearest to ``point`` (projected coords), or None if
    the graph is empty. Brute-force nearest over nodes — fine for a few hundred
    destinations against tens of thousands of nodes when vectorised by callers;
    here kept simple/clear for the unit test and small inputs.
    """
    nodes = list(g.nodes())
    if not nodes:
        return None
    px, py = point.x, point.y
    best = None
    best_d2 = float("inf")
    for nx_, ny_ in nodes:
        d2 = (nx_ - px) ** 2 + (ny_ - py) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best = (nx_, ny_)
    return best


# =============================================================================
# Data loading / graph assembly (uses big inputs)
# =============================================================================

def _read(path_stem: str) -> gpd.GeoDataFrame:
    return gpd.read_parquet(PROCESSED / f"{path_stem}.parquet")


def _to_feet(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    return gdf.to_crs(FEET_CRS)


def build_sidewalk_graph(sidewalk_v6_ft: gpd.GeoDataFrame,
                         standalone_ft: gpd.GeoDataFrame) -> nx.Graph:
    """Pedestrian graph: covered road segments (n_sides_covered >= 1) UNION
    standalone footway=sidewalk lines, snapped at SNAP_TOL_FT. Inputs already in
    feet CRS."""
    covered = sidewalk_v6_ft[sidewalk_v6_ft["n_sides_covered"] >= 1]
    lines = list(covered.geometry) + list(standalone_ft.geometry)
    return build_graph_from_lines(lines, snap_tol=SNAP_TOL_FT)


def build_street_graph(highways_ft: gpd.GeoDataFrame) -> nx.Graph:
    """Street graph from OSM vehicular highways (feet CRS)."""
    return build_graph_from_lines(list(highways_ft.geometry), snap_tol=SNAP_TOL_FT)


def _nearest_node_kdtree(g: nx.Graph, pts_xy):
    """Vectorised nearest-node lookup for many query points via scipy cKDTree,
    falling back to brute force if scipy is unavailable. Returns a list of node
    keys (one per query point), or None entries when the graph is empty."""
    nodes = list(g.nodes())
    if not nodes:
        return [None] * len(pts_xy)
    arr = np.asarray(nodes, dtype=float)
    try:
        from scipy.spatial import cKDTree
        tree = cKDTree(arr)
        _, idx = tree.query(np.asarray(pts_xy, dtype=float))
        return [tuple(arr[i]) for i in np.atleast_1d(idx)]
    except Exception:  # noqa: BLE001 — fall back to brute force
        out = []
        for px, py in pts_xy:
            d2 = (arr[:, 0] - px) ** 2 + (arr[:, 1] - py) ** 2
            out.append(tuple(arr[int(d2.argmin())]))
        return out


# =============================================================================
# Product builders
# =============================================================================

def build_islands_geojson(sw_graph: nx.Graph) -> tuple[gpd.GeoDataFrame, dict]:
    """(b) Edges tagged with island_id + island_miles. Returns (gdf_4326, report).
    The gdf geometry is in feet CRS internally then reprojected to 4326."""
    edge_island, island_len = compute_islands(sw_graph)
    rows = []
    for (u, v), island_id in edge_island.items():
        geom = sw_graph[u][v]["geom"]
        miles = island_len[island_id] / FT_PER_MILE
        rows.append({"island_id": int(island_id),
                     "island_miles": round(miles, 4),
                     "geometry": geom})
    cols = ['island_id', 'island_miles', 'geometry']
    gdf = gpd.GeoDataFrame(rows, columns=cols, geometry="geometry", crs=FEET_CRS).to_crs("EPSG:4326")

    total_miles = sum(island_len.values()) / FT_PER_MILE
    largest_miles = (max(island_len.values()) / FT_PER_MILE) if island_len else 0.0
    report = {
        "n_islands": len(island_len),
        "total_sidewalk_miles": round(total_miles, 2),
        "largest_island_miles": round(largest_miles, 2),
        "largest_island_pct": round(100.0 * largest_miles * FT_PER_MILE / sum(island_len.values()), 2)
        if island_len else 0.0,
    }
    return gdf, report


def build_walksheds_geojson(stations_4326: gpd.GeoDataFrame,
                            sw_graph: nx.Graph,
                            st_graph: nx.Graph) -> tuple[gpd.GeoDataFrame, dict]:
    """(c) Per Metro-North station: 1-mile network walkshed on each graph and the
    sidewalk_score. Output geometry = the sidewalk walkshed hull (4326)."""
    stations_ft = stations_4326.to_crs(FEET_CRS)
    pts_xy = [(g.x, g.y) for g in stations_ft.geometry]
    sw_nearest = _nearest_node_kdtree(sw_graph, pts_xy)
    st_nearest = _nearest_node_kdtree(st_graph, pts_xy)

    rows = []
    scores = []
    for i, (_, st_row) in enumerate(stations_4326.iterrows()):
        name = st_row.get("stop_name") or f"station_{i}"
        sw_src = sw_nearest[i]
        st_src = st_nearest[i]

        sw_nodes = []
        if sw_src is not None and sw_graph.has_node(sw_src):
            sw_reach = nx.single_source_dijkstra_path_length(
                sw_graph, sw_src, cutoff=WALKSHED_CUTOFF_FT, weight="length")
            sw_nodes = list(sw_reach.keys())
        st_nodes = []
        if st_src is not None and st_graph.has_node(st_src):
            st_reach = nx.single_source_dijkstra_path_length(
                st_graph, st_src, cutoff=WALKSHED_CUTOFF_FT, weight="length")
            st_nodes = list(st_reach.keys())

        score = sidewalk_score(sw_nodes, st_nodes)
        if score is not None:
            scores.append(score)

        # Sidewalk walkshed polygon (convex hull). Fall back to the station point
        # buffered slightly so the feature is always valid geometry.
        if sw_nodes:
            points = MultiPoint([Point(x, y) for x, y in sw_nodes])
            hull_ft = points.convex_hull
            # Any number of collinear nodes yields a line, not an area.
            if hull_ft.geom_type != "Polygon":
                hull_ft = hull_ft.buffer(50.0) if len(sw_nodes) >= 3 else points.buffer(50.0)
        else:
            hull_ft = stations_ft.geometry.iloc[i].buffer(50.0)

        rows.append({
            "station": name,
            "sidewalk_score": round(score, 4) if score is not None else None,
            "n_sidewalk_nodes": len(sw_nodes),
            "n_street_nodes": len(st_nodes),
            "geometry": hull_ft,
        })

    cols = ['station', 'sidewalk_score', 'n_sidewalk_nodes', 'n_street_nodes', 'geometry']
    gdf = gpd.GeoDataFrame(rows, columns=cols, geometry="geometry", crs=FEET_CRS).to_crs("EPSG:4326")
    valid = [s for s in scores if s is not None]
    report = {
        "n_stations": len(rows),
        "n_scored": len(valid),
        "mean_sidewalk_score": round(float(np.mean(valid)), 4) if valid else None,
        "median_sidewalk_score": round(float(np.median(valid)), 4) if valid else None,
    }
    return gdf, report


def build_gap_rates(sidewalk_v6_ft: gpd.GeoDataFrame,
                    dests: dict[str, gpd.GeoDataFrame]) -> dict:
    """(d) Gap-rate near destinations for two straight-line radii (0.25, 0.5 mi).

    Segment membership is by centroid-within-buffer. Returns a JSON-able dict
    with per-type aggregate gap rates + a per-destination list for the frontend.
    """
    # Precompute centroid coordinates once. Spatial index hits are positions,
    # including when the GeoDataFrame has non-contiguous row labels.
    seg_cent = sidewalk_v6_ft.geometry.centroid
    xs = seg_cent.x.to_numpy()
    ys = seg_cent.y.to_numpy()
    lengths = sidewalk_v6_ft["road_length_ft"].to_numpy(dtype=float)
    labels = sidewalk_v6_ft["coverage_type"]
    if not np.isfinite(lengths).all() or (lengths < 0).any():
        raise ValueError("Road lengths must be finite and non-negative")
    if not labels.isin(["none", "one_side", "both_sides"]).all():
        raise ValueError("Unknown coverage type")
    uncovered = labels.eq("none").to_numpy(dtype=bool)
    sindex = seg_cent.sindex

    radii = {"quarter_mile": 0.25 * FT_PER_MILE, "half_mile": 0.5 * FT_PER_MILE}
    out: dict = {"radii_ft": {k: round(v, 1) for k, v in radii.items()}, "by_type": {}}

    for dtype, gdf in dests.items():
        gdf_ft = gdf.to_crs(FEET_CRS)
        # Lon/lat in 4326 for the frontend, paired positionally with gdf_ft rows.
        gdf_ll = gdf.to_crs("EPSG:4326")
        ll = [(round(g.x, 6), round(g.y, 6)) for g in gdf_ll.geometry]
        per_dest = []
        agg = {k: {"gap_ft": 0.0, "total_ft": 0.0, "rates": []} for k in radii}
        for j, (_, drow) in enumerate(gdf_ft.iterrows()):
            pt = drow.geometry
            name = drow.get("name") or drow.get("stop_name") or ""
            rec = {"name": str(name), "lon": ll[j][0], "lat": ll[j][1]}
            for r_name, r_ft in radii.items():
                # candidate centroids within the bounding box of the buffer
                minx, miny, maxx, maxy = pt.x - r_ft, pt.y - r_ft, pt.x + r_ft, pt.y + r_ft
                cand = list(sindex.intersection((minx, miny, maxx, maxy)))
                if not cand:
                    rec[f"gap_rate_{r_name}"] = None
                    continue
                cand = np.asarray(cand)
                d2 = (xs[cand] - pt.x) ** 2 + (ys[cand] - pt.y) ** 2
                within = cand[d2 <= r_ft ** 2]
                w_len = lengths[within]
                total = float(w_len.sum())
                gap = float(w_len[uncovered[within]].sum())
                rate = gap / total if total else None
                rec[f"gap_rate_{r_name}"] = round(rate, 4) if rate is not None else None
                agg[r_name]["gap_ft"] += gap
                agg[r_name]["total_ft"] += total
                if rate is not None:
                    agg[r_name]["rates"].append(rate)
            per_dest.append(rec)

        type_summary = {}
        for r_name in radii:
            a = agg[r_name]
            overall = (a["gap_ft"] / a["total_ft"]) if a["total_ft"] > 0 else None
            rates = a["rates"]
            type_summary[r_name] = {
                "overall_gap_rate": round(overall, 4) if overall is not None else None,
                "mean_per_dest_gap_rate": round(float(np.mean(rates)), 4) if rates else None,
                "median_per_dest_gap_rate": round(float(np.median(rates)), 4) if rates else None,
                "n_destinations_with_segments": len(rates),
            }
        out["by_type"][dtype] = {"summary": type_summary, "destinations": per_dest}
    return out


def build_segment_gap_ratio(sidewalk_v6: gpd.GeoDataFrame) -> pd.DataFrame:
    """(e) Per-segment gap_ratio = n_sides_covered/2 + 3-class label, keyed by
    road_id. A convenience export (the v6 tiles already carry coverage_type)."""
    df = sidewalk_v6[["road_id", "n_sides_covered", "coverage_type"]].copy()
    df["gap_ratio"] = df["n_sides_covered"].astype(float) / 2.0
    label = {0.0: "no_coverage", 0.5: "one_side", 1.0: "both_sides"}
    df["gap_class"] = df["gap_ratio"].map(label).fillna("unknown")
    return df


# =============================================================================
# IO + tiling
# =============================================================================

def _write_geojson(gdf: gpd.GeoDataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if len(gdf) == 0:
        path.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    else:
        if path.exists():
            path.unlink()
        gdf.to_file(path, driver="GeoJSON")


def _to_wsl_path(p: Path) -> str:
    posix = Path(p).resolve().as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def build_tiles(islands_gj: Path, walksheds_gj: Path) -> None:
    """Tile islands + walksheds into one PMTiles archive (layers islands, walksheds)."""
    PMTILES_OUT.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "wsl", "tippecanoe",
        "-zg",
        "--minimum-zoom=8",
        "--maximum-zoom=14",
        "--drop-densest-as-needed",
        "--force",
        "-o", _to_wsl_path(PMTILES_OUT),
        "-L", f"islands:{_to_wsl_path(islands_gj)}",
        "-L", f"walksheds:{_to_wsl_path(walksheds_gj)}",
    ]
    run(cmd, check=True)


# =============================================================================
# Orchestration
# =============================================================================

def main(do_tiles: bool = True) -> int:
    import time
    t0 = time.time()
    print("Loading inputs...", file=sys.stderr)
    v6 = _read("westchester_sidewalk_v6_enriched")
    highways = _read("osm_highways")
    sw_tags = _read("sidewalk_osm_tags")
    standalone = sw_tags[sw_tags["is_standalone"] == True]  # noqa: E712
    metronorth = _read("dest_metronorth")
    schools = _read("dest_schools")

    print("  ENGINE: networkx (pandana available but unused — see module docstring)",
          file=sys.stderr)

    v6_ft = _to_feet(v6)
    highways_ft = _to_feet(highways)
    standalone_ft = _to_feet(standalone)

    print("Building graphs...", file=sys.stderr)
    sw_graph = build_sidewalk_graph(v6_ft, standalone_ft)
    st_graph = build_street_graph(highways_ft)
    print(f"  sidewalk graph: {sw_graph.number_of_nodes()} nodes / "
          f"{sw_graph.number_of_edges()} edges", file=sys.stderr)
    print(f"  street graph:   {st_graph.number_of_nodes()} nodes / "
          f"{st_graph.number_of_edges()} edges", file=sys.stderr)

    # (b) islands
    print("Computing islands of connectivity...", file=sys.stderr)
    islands_gdf, islands_report = build_islands_geojson(sw_graph)
    islands_gj = PROCESSED / "islands.geojson"
    _write_geojson(islands_gdf, islands_gj)
    islands_gdf.to_parquet(PROCESSED / "islands.parquet", compression="zstd")

    # (c) walksheds
    print("Computing Metro-North walksheds + sidewalk scores...", file=sys.stderr)
    walksheds_gdf, walk_report = build_walksheds_geojson(metronorth, sw_graph, st_graph)
    walksheds_gj = PROCESSED / "walksheds.geojson"
    _write_geojson(walksheds_gdf, walksheds_gj)

    # (d) gap rates
    print("Computing gap-rates near destinations...", file=sys.stderr)
    gap = build_gap_rates(v6_ft, {"schools": schools, "metronorth": metronorth})
    (PROCESSED / "gap_rates.json").write_text(json.dumps(gap, indent=2), encoding="utf-8")

    # (e) per-segment gap ratio
    seg_ratio = build_segment_gap_ratio(v6)
    seg_ratio.to_parquet(PROCESSED / "segment_gap_ratio.parquet", compression="zstd")

    # (f) web-map JSON artifacts: copy gap_rates.json into public/data + write a
    # small analysis_summary.json (connectivity headline + Theil disparity) the
    # public stats panel fetches. Kept in its own module so it can be re-run
    # cheaply (build_analysis_summary.py) without re-running the pandana pipeline.
    try:
        from build_analysis_summary import main as build_summary  # type: ignore
    except ImportError:  # when run as a module
        from .build_analysis_summary import main as build_summary  # type: ignore
    build_summary()

    # Report
    school_q = gap["by_type"]["schools"]["summary"]["quarter_mile"]["overall_gap_rate"]
    print("\n=== Network analysis report ===")
    print(f"islands: {islands_report}")
    print(f"walksheds: {walk_report}")
    print(f"schools within 0.25mi overall gap-rate: {school_q}")
    print(f"mn within 0.25mi overall gap-rate: "
          f"{gap['by_type']['metronorth']['summary']['quarter_mile']['overall_gap_rate']}")

    if do_tiles:
        print("\nBuilding overlays-analysis.pmtiles...", file=sys.stderr)
        build_tiles(islands_gj, walksheds_gj)
        if PMTILES_OUT.exists():
            print(f"Wrote {PMTILES_OUT} "
                  f"({PMTILES_OUT.stat().st_size / 1024:.1f} KB)", file=sys.stderr)

    print(f"\nRuntime: {time.time() - t0:.1f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    main(do_tiles="--no-tiles" not in sys.argv)
