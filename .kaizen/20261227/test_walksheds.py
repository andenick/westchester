"""Offline walkshed checks in US survey feet. Set PYTHONPATH=Technical."""
from math import dist
from statistics import median
from time import perf_counter

import geopandas as gpd
import networkx as nx
from shapely.geometry import LineString, Point
from src.etl import compute_network_analysis as network


def test_collinear_walksheds_have_area():
    source = (700000, 800000)
    nodes = [(source[0] + i * 250, source[1]) for i in range(3)]
    graph = network.build_graph_from_lines(
        [LineString([u, v]) for u, v in zip(nodes, nodes[1:])]
    )
    stations = gpd.GeoDataFrame(geometry=[Point(source)], crs=network.FEET_CRS)
    result, _ = network.build_walksheds_geojson(stations.to_crs(4326), graph, graph)
    assert result.n_sidewalk_nodes.tolist() == [3]
    assert result.crs.to_epsg() == 4326
    assert result.geometry.iloc[0].geom_type == "Polygon"
    assert result.to_crs(network.FEET_CRS).area.iloc[0] > 0


def test_reference_distances():
    """A fixed graph with parallel, indirect and disconnected paths."""
    from random import Random
    rng = Random(718)
    coords = [(i * 400, j * 400) for i in range(20) for j in range(20)]
    paths = []
    ref = nx.Graph()
    for x, y in coords:
        for v in ((x + 400, y), (x, y + 400)):
            if v not in coords or ((x < 5600) != (v[0] < 5600)):
                continue
            u = x, y
            for _ in range(1 + (rng.random() < .18)):
                path = [u, (x + rng.randrange(10, 300), y + rng.randrange(10, 300)), v]
                paths.append(path)
                weight = sum(dist(a, b) for a, b in zip(path, path[1:]))
                if not ref.has_edge(u, v) or ref[u][v]["weight"] > weight:
                    ref.add_edge(u, v, weight=weight)
    starts = rng.sample(coords, 16)
    expected = [nx.single_source_bellman_ford_path_length(ref, u) for u in starts]
    lines = [LineString(p) for p in paths]

    def run():
        graph = network.build_graph_from_lines(lines)
        return [nx.single_source_dijkstra_path_length(graph, u, weight="length") for u in starts]

    samples = []
    missing = sum(len(coords) - len(d) for d in expected)
    assert missing > 0
    for i in range(6):
        start = perf_counter()
        results = run()
        elapsed = perf_counter() - start
        if i:
            samples.append(elapsed)
        for actual, target in zip(results, expected):
            assert set(actual) == set(target)
            assert max(abs(actual[k] - target[k]) for k in target) <= 1e-8
    print(f"{len(coords)} nodes, {len(lines)} lines, {missing} disconnected pairs, "
          f"5 warm passes median {median(samples):.4f}s, max {max(samples):.4f}s")
