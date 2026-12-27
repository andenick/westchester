# westchester · Second Kaizen review

Reviewed `3d90e30ed9d1e77fcc8dbc9b2409d1eb1f91d2d8` on `kaizen/2026-12-26`. The first review logged **STATIC** for its selected check. This review records **PASS** for the scope below.

## Evidence

60 existing offline tests and 2 new tests passed. On a fixed 400-node, 873-line graph, 4,160 finite distances matched independent lengths and Bellman-Ford within 1e-8. All 2,240 unreachable pairs stayed absent. Five warm runs took 0.1905 s median and 0.3490 s maximum.

## Discriminating controls

Three collinear reachable nodes returned a LineString before the fix. Their buffered hull now has positive area and is exported in EPSG:4326. The graph includes alternate routes and disconnected components.

## Reproduction

Run from a clean temporary checkout with the stated dependencies. Preserve the original inputs and earlier review records.

```sh
cd Technical && PYTHONPATH=. PROJ_NETWORK=OFF PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -s -p no:cacheprovider tests/etl ../.kaizen/20261227 -m 'not live and not smoke' -k 'not pull_border and not fetch_highways_returns and not fetch_osm_returns and not pull_layer and not build_sidewalks_pmtiles'
```

## Open scope

12 live, smoke or platform checks deselected. Seven unregistered-marker warnings. Timings describe a shared host and synthetic graph only.

This is a scoped engineering check. The original data, application, device and release gates still apply. No metric limit was relaxed.
