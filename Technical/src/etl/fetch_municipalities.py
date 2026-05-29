#!/usr/bin/env python3
"""Fetch Westchester County municipal boundaries (cities, towns, villages).

Source: NYS GIS Clearinghouse — NYS_Civil_Boundaries MapServer
  https://gisservices.its.ny.gov/arcgis/rest/services/NYS_Civil_Boundaries/MapServer
  Layers: 4 (Cities), 5 (Towns), 7 (Villages)
  Filter: COUNTY = 'Westchester'

Westchester has 48 governmental municipalities under NY's overlapping
city/town/village system (6 cities + 19 towns + 23 villages = 48).

Output: Technical/src/webmap/public/data/municipalities.geojson (EPSG:4326)
  Properties retained: name, type (city/town/village), county, fips_code,
                       gnis_id, area_sq_mi, pop2020

Acquisition date: 2026-05-28
Author: Westchester Sidewalks project, Phase 1 / Task 1.M

Usage:
    python fetch_municipalities.py
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from shapely.geometry import mapping, shape


# Simplification tolerance in degrees. ~0.0001 deg ~= 11 m at this latitude,
# which is well below the visual resolution of municipal outlines at z8-z14.
# Empirically reduces the fetched payload (~1 MB) by ~75% with no perceptible
# visual change. Keep topology preservation on so polygons don't crack.
SIMPLIFY_TOLERANCE_DEG = 0.0001

# Repo paths
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]  # .../Westchester
OUTPUT_DIR = REPO_ROOT / "Technical" / "src" / "webmap" / "public" / "data"
OUTPUT_PATH = OUTPUT_DIR / "municipalities.geojson"

# NYS Civil Boundaries — layer IDs to municipality type
BASE_URL = "https://gisservices.its.ny.gov/arcgis/rest/services/NYS_Civil_Boundaries/MapServer"
LAYERS = {
    4: "city",
    5: "town",
    7: "village",
}

# Out fields per layer. Villages schema lacks MUNI_TYPE (the layer 7 field list
# uses TOWN instead — see acquisition notes), so the field set differs slightly.
COMMON_FIELDS = ["NAME", "COUNTY", "FIPS_CODE", "GNIS_ID", "POP2020", "CALC_SQ_MI"]
LAYER_FIELDS = {
    4: COMMON_FIELDS + ["MUNI_TYPE"],
    5: COMMON_FIELDS + ["MUNI_TYPE"],
    7: COMMON_FIELDS + ["TOWN"],  # villages have a parent-town field, not MUNI_TYPE
}


def _round_geom(geom: dict, precision: int = 5) -> dict:
    """Recursively round coordinate floats in a GeoJSON geometry dict."""
    def _r(seq):
        if isinstance(seq, (list, tuple)):
            # Leaf coordinate pair / triple — round each scalar
            if seq and isinstance(seq[0], (int, float)):
                return [round(float(v), precision) for v in seq]
            return [_r(s) for s in seq]
        return seq

    geom = dict(geom)
    if "coordinates" in geom:
        geom["coordinates"] = _r(geom["coordinates"])
    return geom


def fetch_layer(layer_id: int, layer_type: str) -> list[dict]:
    """Query one MapServer layer for Westchester County features as GeoJSON."""
    params = {
        "where": "COUNTY = 'Westchester'",
        "outFields": ",".join(LAYER_FIELDS[layer_id]),
        "outSR": "4326",
        "f": "geojson",
        "resultRecordCount": "1000",
    }
    url = f"{BASE_URL}/{layer_id}/query?" + urllib.parse.urlencode(params)
    print(f"  GET layer {layer_id} ({layer_type}): {url[:100]}...", file=sys.stderr)
    with urllib.request.urlopen(url, timeout=60) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "features" not in payload:
        raise RuntimeError(f"Layer {layer_id} returned no 'features' key: {payload!r}")
    features = payload["features"]
    print(f"    -> {len(features)} features", file=sys.stderr)

    # Tag each feature with the layer-derived type and slim properties
    cleaned = []
    for feat in features:
        props = feat.get("properties") or {}
        slim = {
            "name": props.get("NAME"),
            "type": layer_type,  # canonical: city/town/village
            "county": props.get("COUNTY"),
            "fips_code": props.get("FIPS_CODE"),
            "gnis_id": props.get("GNIS_ID"),
            "pop2020": props.get("POP2020"),
            "area_sq_mi": round(props.get("CALC_SQ_MI"), 4) if props.get("CALC_SQ_MI") else None,
        }
        # Provenance fields that differ by layer
        if "MUNI_TYPE" in props:
            slim["muni_type_src"] = props.get("MUNI_TYPE")
        if "TOWN" in props:
            slim["parent_town"] = props.get("TOWN")

        # Simplify geometry to shrink the on-the-wire payload. Round coordinates
        # to 5 decimals (~1 m at this latitude) afterward to drop float noise.
        geom = feat.get("geometry")
        if geom is not None:
            try:
                geom_obj = shape(geom).simplify(
                    SIMPLIFY_TOLERANCE_DEG, preserve_topology=True
                )
                geom = _round_geom(mapping(geom_obj), precision=5)
            except Exception as exc:  # pragma: no cover — defensive
                print(f"    !! simplify failed for {slim['name']}: {exc}", file=sys.stderr)
        cleaned.append({
            "type": "Feature",
            "properties": slim,
            "geometry": geom,
        })
    return cleaned


def main() -> int:
    print("Fetching Westchester County municipal boundaries from NYS Civil Boundaries...", file=sys.stderr)
    all_features: list[dict] = []
    for layer_id, layer_type in LAYERS.items():
        all_features.extend(fetch_layer(layer_id, layer_type))

    fc = {
        "type": "FeatureCollection",
        "name": "westchester_municipalities",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::4326"}},
        "metadata": {
            "source": "NYS GIS Clearinghouse — NYS_Civil_Boundaries MapServer (layers 4/5/7)",
            "source_url": BASE_URL,
            "filter": "COUNTY = 'Westchester'",
            "acquired": "2026-05-28",
            "feature_count": len(all_features),
        },
        "features": all_features,
    }

    # Tally for sanity check
    by_type: dict[str, int] = {}
    for f in all_features:
        t = f["properties"]["type"]
        by_type[t] = by_type.get(t, 0) + 1
    print(f"Totals: {by_type} (total={len(all_features)})", file=sys.stderr)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    # Compact JSON (no indent) to keep size small
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(fc, f, separators=(",", ":"), ensure_ascii=False)
    size_kb = OUTPUT_PATH.stat().st_size / 1024
    print(f"Wrote {OUTPUT_PATH} ({size_kb:.1f} KB, {len(all_features)} features)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
