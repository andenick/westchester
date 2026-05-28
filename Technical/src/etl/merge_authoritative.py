"""Ingest authoritative sidewalk geometry from Westchester County GIS.

Endpoint discovered: https://giswww.westchestergov.com/ArcGIS/rest/services/DataHub_BasemapPlanimetrics/MapServer
  layer 8 = "Sidewalks" (esriGeometryPolygon, 77,558 features, native SR EPSG:2260 NY State Plane,
  maxRecordCount 1000, supportsPagination=True). Requested with outSR=4326.
  NOTE: the CADWMS/MapServer service is token-locked (error 499 "Token Required"), so the
  public DataHub_BasemapPlanimetrics service is used instead.
Acquired: 2026-05-28

Writes: Technical/data/processed/sidewalk_authoritative_westchester.parquet
"""
from __future__ import annotations
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests
from io import BytesIO

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
OUT = PROJECT_ROOT / "Technical/data/processed/sidewalk_authoritative_westchester.parquet"

# Discovered endpoint:
SERVICE_URL = "https://giswww.westchestergov.com/ArcGIS/rest/services/DataHub_BasemapPlanimetrics/MapServer"
SIDEWALK_LAYER_ID = 8  # "Sidewalks" layer in DataHub_BasemapPlanimetrics


def pull_layer(service_url: str, layer_id: int, page_size: int = 1000) -> gpd.GeoDataFrame:
    """Pull all features from an Esri MapServer/FeatureServer layer as GeoJSON, paginated.

    Default page_size matches the layer maxRecordCount (1000). The ``< page_size``
    short-circuit also covers Esri's ``exceededTransferLimit`` truncation.
    """
    frames: list[gpd.GeoDataFrame] = []
    offset = 0
    while True:
        params = {
            "where": "1=1",
            "outFields": "*",
            "outSR": "4326",
            "f": "geojson",
            "resultOffset": offset,
            "resultRecordCount": page_size,
        }
        r = requests.get(f"{service_url}/{layer_id}/query", params=params, timeout=120)
        r.raise_for_status()
        gdf = gpd.read_file(BytesIO(r.content))
        if len(gdf) == 0:
            break
        frames.append(gdf)
        if len(gdf) < page_size:
            break
        offset += page_size
    if not frames:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    out = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=frames[0].crs)
    if out.crs is None or out.crs.to_epsg() != 4326:
        out = out.set_crs(4326, allow_override=True) if out.crs is None else out.to_crs(4326)
    return out


def main() -> None:
    if SIDEWALK_LAYER_ID is None:
        raise SystemExit("SIDEWALK_LAYER_ID not set — discover it first via the REST ?f=json listing")
    print(f"Pulling sidewalks from {SERVICE_URL}/{SIDEWALK_LAYER_ID}")
    gdf = pull_layer(SERVICE_URL, SIDEWALK_LAYER_ID)
    print(f"  {len(gdf):,} features in EPSG:{gdf.crs.to_epsg() if gdf.crs else '?'}")
    gdf["source_tier"] = "authoritative_municipal"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(OUT, compression="zstd")
    print(f"  Wrote {OUT} ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
