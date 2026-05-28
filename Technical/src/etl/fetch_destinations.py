#!/usr/bin/env python3
"""Walkability destinations ETL — pull point layers for Westchester County, NY.

Phase 3 / Task 3.D. Four destination point layers feed the walkability overlay:

  1. K-12 schools        — NYS GIS "Schools K-12" FeatureServer (public, private,
                           charter), filtered to COUNTY_DESC = 'WESTCHESTER'.
  2. Metro-North stations — MTA GTFS Static (Metro-North) stops.txt, filtered to
                           the Westchester bounding box.
  3. Bee-Line bus stops   — Westchester County Bee-Line GTFS. The only reliable
                           feeds (Transitland / openmobilitydata) are API-key
                           gated; without a key this sublayer is produced EMPTY
                           but valid (see ``fetch_beeline``). No points fabricated.
  4. County parks         — Westchester GeoHub "Parks" point layer
                           (DataHub_CommunityFacilities/MapServer layer 1), the
                           same GIS server used for the sidewalk sources.

Each layer is written as a standalone ``dest_<type>.parquet`` + ``.geojson`` in
EPSG:4326, then all four are tiled into a single PMTiles archive with one named
vector layer per type (``schools``, ``metronorth``, ``beeline``, ``parks``).

Honesty: any source that is unreachable or key-gated yields an empty-but-valid
GeoJSON for that sublayer; the others are still delivered. Per-source counts are
printed at the end so a zero is visible, not hidden.

Acquired: 2026-05-28
Sources:
  - https://gisservices.its.ny.gov/arcgis/rest/services/NYS_Schools/FeatureServer/1
  - http://web.mta.info/developers/data/mnr/google_transit.zip
  - https://giswww.westchestergov.com/ArcGIS/rest/services/DataHub_CommunityFacilities/MapServer/1

Usage:
    python -m src.etl.fetch_destinations          # full ETL + tiles
    python -m src.etl.fetch_destinations --no-tiles
"""
from __future__ import annotations

import io
import math
import sys
import urllib.parse
import zipfile
from pathlib import Path
from subprocess import run

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import Point

# Repo paths. File lives at Westchester/Technical/src/etl/fetch_destinations.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]  # .../Westchester
PROCESSED = PROJECT_ROOT / "Technical" / "data" / "processed"
WEBMAP_DATA = PROJECT_ROOT / "Technical" / "src" / "webmap" / "public" / "data"
PMTILES_OUT = WEBMAP_DATA / "overlays-destinations.pmtiles"

# Westchester County bounding box (south, west, north, east) — same box used by
# the OSM sidewalk ETL so all overlays share one footprint.
BBOX = (40.88, -73.99, 41.37, -73.48)

HEADERS = {
    "User-Agent": "Westchester-Sidewalks-ETL/1.0 (research; contact via project repo)"
}

# Upstream endpoints
NYS_SCHOOLS_URL = (
    "https://gisservices.its.ny.gov/arcgis/rest/services/"
    "NYS_Schools/FeatureServer/1/query"
)
MNR_GTFS_URL = "http://web.mta.info/developers/data/mnr/google_transit.zip"
WC_PARKS_URL = (
    "https://giswww.westchestergov.com/ArcGIS/rest/services/"
    "DataHub_CommunityFacilities/MapServer/1/query"
)
# Bee-Line GTFS: the documented Transitland feed is key-gated. Best-effort
# direct-zip candidates are tried before falling back to an empty layer.
BEELINE_GTFS_CANDIDATES = [
    "https://www.beelinebus.com/gtfs/google_transit.zip",
]


# --- pure helpers (unit-tested) ---------------------------------------------

def in_bbox(lat, lon) -> bool:
    """Return True iff (lat, lon) falls inside the Westchester bbox (inclusive).

    Tolerant of ``None`` and non-finite values — those are simply "not in box"
    rather than an error, so callers can filter messy GTFS rows safely.
    """
    try:
        latf, lonf = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if math.isnan(latf) or math.isnan(lonf):
        return False
    south, west, north, east = BBOX
    return (south <= latf <= north) and (west <= lonf <= east)


def parse_gtfs_stops(text: str) -> gpd.GeoDataFrame:
    """Parse a GTFS ``stops.txt`` CSV string into an EPSG:4326 point GeoDataFrame.

    Keeps ``stop_name``, ``stop_lat``, ``stop_lon`` (and ``stop_id`` if present).
    Rows whose lat/lon cannot be parsed as finite floats are dropped. An input
    with only a header yields a valid empty GeoDataFrame.
    """
    df = pd.read_csv(io.StringIO(text), dtype=str)
    keep = [c for c in ("stop_id", "stop_name", "stop_lat", "stop_lon") if c in df.columns]
    df = df[keep] if keep else df
    df["stop_lat"] = pd.to_numeric(df.get("stop_lat"), errors="coerce")
    df["stop_lon"] = pd.to_numeric(df.get("stop_lon"), errors="coerce")
    df = df.dropna(subset=["stop_lat", "stop_lon"]).reset_index(drop=True)
    geometry = [Point(lon, lat) for lat, lon in zip(df["stop_lat"], df["stop_lon"])]
    return gpd.GeoDataFrame(df, geometry=geometry, crs="EPSG:4326")


def _empty_points(columns: list[str]) -> gpd.GeoDataFrame:
    """An empty-but-valid EPSG:4326 point GeoDataFrame with the given columns."""
    df = pd.DataFrame({c: [] for c in columns})
    return gpd.GeoDataFrame(df, geometry=[], crs="EPSG:4326")


def _arcgis_geojson(url: str, where: str, out_fields: str) -> dict:
    """Query an ArcGIS REST layer for GeoJSON features in EPSG:4326."""
    params = {
        "where": where,
        "outFields": out_fields,
        "outSR": "4326",
        "f": "geojson",
        "resultRecordCount": "2000",
    }
    full = f"{url}?{urllib.parse.urlencode(params)}"
    r = requests.get(full, headers=HEADERS, timeout=90)
    r.raise_for_status()
    return r.json()


def _features_to_points(features: list[dict], field_map: dict[str, str]) -> gpd.GeoDataFrame:
    """Convert ArcGIS GeoJSON point features into a slim point GeoDataFrame.

    ``field_map`` maps output column name -> source property key. Features whose
    geometry is missing or non-point are skipped.
    """
    records = []
    for feat in features:
        geom = feat.get("geometry") or {}
        if geom.get("type") != "Point":
            continue
        coords = geom.get("coordinates") or []
        if len(coords) < 2:
            continue
        lon, lat = float(coords[0]), float(coords[1])
        props = feat.get("properties") or {}
        rec = {out: props.get(src) for out, src in field_map.items()}
        rec["lat"] = round(lat, 6)
        rec["lon"] = round(lon, 6)
        rec["geometry"] = Point(lon, lat)
        records.append(rec)
    if not records:
        return _empty_points(list(field_map) + ["lat", "lon"])
    return gpd.GeoDataFrame(records, crs="EPSG:4326")


# --- per-source fetchers -----------------------------------------------------

def fetch_schools() -> gpd.GeoDataFrame:
    """K-12 schools in Westchester from the NYS Schools FeatureServer (layer 1)."""
    payload = _arcgis_geojson(
        NYS_SCHOOLS_URL,
        where="COUNTY_DESC = 'WESTCHESTER'",
        out_fields="POPULAR_NAME,LEGAL_NAME,INST_TYPE_DESC,INSTSUBTYPDESC,PHYSCITY",
    )
    feats = payload.get("features", [])
    gdf = _features_to_points(
        feats,
        {
            "name": "POPULAR_NAME",
            "legal_name": "LEGAL_NAME",
            "school_type": "INST_TYPE_DESC",
            "school_subtype": "INSTSUBTYPDESC",
            "city": "PHYSCITY",
        },
    )
    return gdf


def fetch_metronorth() -> gpd.GeoDataFrame:
    """Metro-North stations within the Westchester bbox from MTA GTFS stops.txt."""
    r = requests.get(MNR_GTFS_URL, headers=HEADERS, timeout=120)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        stops_text = zf.read("stops.txt").decode("utf-8-sig")
    gdf = parse_gtfs_stops(stops_text)
    if len(gdf):
        mask = gdf.apply(lambda row: in_bbox(row["stop_lat"], row["stop_lon"]), axis=1)
        gdf = gdf[mask].reset_index(drop=True)
    # GTFS lists parent stations + child platforms; for Metro-North the
    # station-level rows are the meaningful destination points. Drop exact
    # name/coord duplicates so one dot per station.
    if len(gdf):
        gdf = gdf.drop_duplicates(subset=["stop_name"]).reset_index(drop=True)
    return gdf


def fetch_beeline() -> tuple[gpd.GeoDataFrame, str]:
    """Bee-Line bus stops within the Westchester bbox.

    The reliable Bee-Line GTFS feeds (Transitland, openmobilitydata) require an
    API key; the county does not publish an unauthenticated GTFS zip we can
    locate. We make a best effort on direct-zip candidates, then fall back to an
    empty-but-valid layer rather than fabricating points.

    Returns (gdf, status) where status documents how it was obtained.
    """
    for url in BEELINE_GTFS_CANDIDATES:
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                stops_text = zf.read("stops.txt").decode("utf-8-sig")
            gdf = parse_gtfs_stops(stops_text)
            if len(gdf):
                mask = gdf.apply(
                    lambda row: in_bbox(row["stop_lat"], row["stop_lon"]), axis=1
                )
                gdf = gdf[mask].reset_index(drop=True)
            return gdf, f"ok ({url})"
        except Exception as exc:  # noqa: BLE001 — any failure -> fall through
            print(f"  Bee-Line candidate failed: {url} ({exc})", file=sys.stderr)
    empty = _empty_points(["stop_id", "stop_name", "stop_lat", "stop_lon"])
    return empty, "skipped: GTFS key-gated / no public unauthenticated feed found"


def fetch_parks() -> gpd.GeoDataFrame:
    """County park points from the Westchester GeoHub CommunityFacilities layer."""
    payload = _arcgis_geojson(
        WC_PARKS_URL,
        where="1=1",
        out_fields="NAME,MUNICIPAL,LANDUSE,STATUS,OPENCODE",
    )
    feats = payload.get("features", [])
    gdf = _features_to_points(
        feats,
        {
            "name": "NAME",
            "municipality": "MUNICIPAL",
            "landuse": "LANDUSE",
            "status": "STATUS",
        },
    )
    # The county layer already covers Westchester, but clip to bbox for safety.
    if len(gdf):
        gdf = gdf[gdf.apply(lambda r: in_bbox(r["lat"], r["lon"]), axis=1)].reset_index(
            drop=True
        )
    return gdf


# --- IO + tiling -------------------------------------------------------------

def _write_layer(gdf: gpd.GeoDataFrame, stem: str) -> tuple[Path, Path]:
    """Write a layer to parquet + geojson in the processed dir. Returns paths."""
    PROCESSED.mkdir(parents=True, exist_ok=True)
    pq = PROCESSED / f"dest_{stem}.parquet"
    gj = PROCESSED / f"dest_{stem}.geojson"
    gdf.to_parquet(pq, compression="zstd")
    # GeoPandas refuses to write an empty GeoDataFrame to GeoJSON via Fiona, so
    # emit a hand-rolled empty FeatureCollection to keep the file valid.
    if len(gdf) == 0:
        gj.write_text(
            '{"type":"FeatureCollection","features":[]}', encoding="utf-8"
        )
    else:
        gdf.to_file(gj, driver="GeoJSON")
    return pq, gj


def _to_wsl_path(p: Path) -> str:
    """Convert a Windows absolute path to its /mnt/<drive>/... WSL form."""
    posix = Path(p).resolve().as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def build_tiles(layer_geojson: dict[str, Path]) -> None:
    """Tile per-type GeoJSONs into one PMTiles archive with named layers.

    ``layer_geojson`` maps tippecanoe layer name -> GeoJSON path. Layers whose
    GeoJSON has zero features are omitted from the ``-L`` list (tippecanoe errors
    on a layer with no features), and that omission is reported.
    """
    PMTILES_OUT.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "wsl", "tippecanoe",
        "-zg",
        "--minimum-zoom=8",
        "--maximum-zoom=15",
        "-r1",                       # keep every point (no dot-dropping)
        "--force",
        "-o", _to_wsl_path(PMTILES_OUT),
    ]
    included, omitted = [], []
    for name, gj in layer_geojson.items():
        gdf = gpd.read_file(gj) if gj.exists() else _empty_points([])
        if len(gdf) == 0:
            omitted.append(name)
            continue
        cmd += ["-L", f"{name}:{_to_wsl_path(gj)}"]
        included.append(name)
    if not included:
        raise RuntimeError("No non-empty destination layers to tile.")
    print(f"  tippecanoe layers included: {included}; omitted (empty): {omitted}")
    run(cmd, check=True)


def main(do_tiles: bool = True) -> int:
    results: dict[str, int] = {}
    notes: dict[str, str] = {}
    geojsons: dict[str, Path] = {}

    print("Fetching destination layers for Westchester County...", file=sys.stderr)

    # 1. Schools
    try:
        schools = fetch_schools()
    except Exception as exc:  # noqa: BLE001
        print(f"  schools FAILED: {exc}", file=sys.stderr)
        schools = _empty_points(["name", "school_type", "city", "lat", "lon"])
        notes["schools"] = f"failed: {exc}"
    _, gj = _write_layer(schools, "schools")
    geojsons["schools"] = gj
    results["schools"] = len(schools)

    # 2. Metro-North
    try:
        mnr = fetch_metronorth()
    except Exception as exc:  # noqa: BLE001
        print(f"  Metro-North FAILED: {exc}", file=sys.stderr)
        mnr = _empty_points(["stop_id", "stop_name", "stop_lat", "stop_lon"])
        notes["metronorth"] = f"failed: {exc}"
    _, gj = _write_layer(mnr, "metronorth")
    geojsons["metronorth"] = gj
    results["metronorth"] = len(mnr)

    # 3. Bee-Line (may be empty by design — key-gated)
    beeline, bl_status = fetch_beeline()
    notes["beeline"] = bl_status
    _, gj = _write_layer(beeline, "beeline")
    geojsons["beeline"] = gj
    results["beeline"] = len(beeline)

    # 4. Parks
    try:
        parks = fetch_parks()
    except Exception as exc:  # noqa: BLE001
        print(f"  parks FAILED: {exc}", file=sys.stderr)
        parks = _empty_points(["name", "municipality", "lat", "lon"])
        notes["parks"] = f"failed: {exc}"
    _, gj = _write_layer(parks, "parks")
    geojsons["parks"] = gj
    results["parks"] = len(parks)

    print("\nPer-source counts:")
    for k in ("schools", "metronorth", "beeline", "parks"):
        note = f"  [{notes[k]}]" if k in notes else ""
        print(f"  {k:11s}: {results[k]:>5d}{note}")

    if do_tiles:
        print("\nBuilding combined PMTiles...", file=sys.stderr)
        build_tiles(geojsons)
        if PMTILES_OUT.exists():
            print(
                f"Wrote {PMTILES_OUT} "
                f"({PMTILES_OUT.stat().st_size / 1024:.1f} KB)",
                file=sys.stderr,
            )
    return 0


if __name__ == "__main__":
    main(do_tiles="--no-tiles" not in sys.argv)
