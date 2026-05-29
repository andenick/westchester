#!/usr/bin/env python3
"""Pull pedestrian-involved fatal crash points for Westchester County, NY.

Source: NHTSA FARS (Fatality Analysis Reporting System) CrashAPI.
  Base:  https://crashviewer.nhtsa.dot.gov/CrashAPI
  Endpoint: /crashes/GetCrashesByLocation
            ?fromCaseYear=<Y1>&toCaseYear=<Y2>&state=36&county=119&format=json
  NY state FIPS = 36, Westchester County FIPS = 119.

FARS records are *fatal* crashes. FARS has roughly an 18-month publication
lag, so we pull the most recent ~5 years that are likely available
(2018-2022). A year that 404s / returns no rows is skipped, not fatal.

Pedestrian filtering
--------------------
GetCrashesByLocation is a crash-level feed and does not always expose person
type. We keep it simple and honest:
  * If the response includes a pedestrian count field (PEDS / PEDESTRIANS /
    PERSONS) we filter to crashes with peds > 0 and set ``ped_involved=True``.
  * Otherwise we keep all fatal crashes with valid coordinates and set a
    best-effort ``ped_involved`` flag based on whatever pedestrian field is
    present (defaulting to False / unknown). The exact field used is printed
    at run time and recorded in the parquet via the ``peds`` column.

Coordinates
-----------
FARS uses sentinel values for unknown lat/lon: 77.7777 / 88.8888 / 99.9999
for latitude and 777.7777 / 888.8888 / 999.9999 for longitude. Longitude is
reported as a positive magnitude (west of the prime meridian) in some feeds;
``clean_coords`` normalises Westchester longitudes to negative. Sentinels and
out-of-range values are dropped.

Acquired: 2026-05-28.
Writes:
  Technical/data/processed/ped_crashes.parquet  (EPSG:4326, Point)
  Technical/data/processed/ped_crashes.geojson  (EPSG:4326, Point)
Tiles to:
  Technical/src/webmap/public/data/overlays-crashes.pmtiles  (layer: crashes)

Fallback: if the FARS host is unreachable / blocked (it returns HTTP 403 from
some datacenter IPs via Akamai), this script still writes an empty-but-valid
GeoJSON + parquet so the frontend layer exists, and exits cleanly.

NYS DOT street-level (non-fatal) crash data requires a FOIL request and is
left as future work; it is intentionally NOT fetched here.

Usage:
    python -m src.etl.fetch_ped_crashes
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import Point

# Repo paths. File lives at Westchester/Technical/src/etl/fetch_ped_crashes.py
# parents: [0]=etl [1]=src [2]=Technical [3]=Westchester
PROJECT_ROOT = Path(__file__).resolve().parents[3]  # .../Westchester
PROCESSED = PROJECT_ROOT / "Technical" / "data" / "processed"
PARQUET_OUT = PROCESSED / "ped_crashes.parquet"
GEOJSON_OUT = PROCESSED / "ped_crashes.geojson"
PMTILES_OUT = (
    PROJECT_ROOT / "Technical" / "src" / "webmap" / "public" / "data"
    / "overlays-crashes.pmtiles"
)

FARS_BASE = "https://crashviewer.nhtsa.dot.gov/CrashAPI"
STATE_FIPS = 36  # New York
COUNTY_FIPS = 119  # Westchester
YEARS = (2018, 2019, 2020, 2021, 2022)  # most recent ~5 likely-available years

HEADERS = {
    "User-Agent": (
        "Westchester-Sidewalks-ETL/1.0 (research; contact via project repo)"
    ),
    "Accept": "application/json",
}

# FARS sentinel coordinate values (unknown / not applicable).
_LAT_SENTINELS = {77.7777, 88.8888, 99.9999}
_LON_SENTINELS = {777.7777, 888.8888, 999.9999}

# Westchester County rough bounding box for a sanity range check.
_LAT_MIN, _LAT_MAX = 40.8, 41.4
_LON_MIN, _LON_MAX = -74.0, -73.4


def clean_coords(lat, lon) -> Optional[tuple[float, float]]:
    """Validate and normalise a FARS (lat, lon) pair.

    Returns ``(lat, lon)`` with longitude as a signed (negative, western)
    value when the pair is a plausible real-world coordinate, otherwise
    ``None``. Drops FARS sentinels (77.7777/88.8888/99.9999 lat,
    777.7777/888.8888/999.9999 lon), null/empty values, null island (0,0),
    and out-of-range values.
    """
    if lat is None or lon is None:
        return None
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None

    # Sentinel checks (rounded to 4dp to match FARS encoding).
    if round(abs(lat_f), 4) in _LAT_SENTINELS:
        return None
    if round(abs(lon_f), 4) in _LON_SENTINELS:
        return None

    # Normalise longitude to a signed western value. FARS sometimes reports
    # longitude as a positive magnitude.
    if lon_f > 0:
        lon_f = -lon_f

    # Range sanity: valid earth coords, and reject null island.
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lon_f <= 180.0):
        return None
    if lat_f == 0.0 or lon_f == 0.0:
        return None

    return lat_f, lon_f


def _peds_value(rec: dict) -> Optional[int]:
    """Best-effort pedestrian count from a FARS crash record, if present."""
    for key in ("PEDS", "PEDESTRIANS", "NUMPEDS", "PED_COUNT"):
        if key in rec and rec[key] not in (None, ""):
            try:
                return int(float(rec[key]))
            except (TypeError, ValueError):
                continue
    return None


def fetch_year(year: int, timeout: int = 60) -> list[dict]:
    """Fetch raw FARS crash records for ``year`` in Westchester County.

    Returns a list of record dicts (possibly empty). Raises
    ``requests.RequestException`` on network failure and ``RuntimeError`` if
    the host answers with a non-JSON body (e.g. an Akamai 403 HTML page).
    """
    url = f"{FARS_BASE}/crashes/GetCrashesByLocation"
    params = {
        "fromCaseYear": year,
        "toCaseYear": year,
        "state": STATE_FIPS,
        "county": COUNTY_FIPS,
        "format": "json",
    }
    resp = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(
            f"FARS returned HTTP {resp.status_code} for {year} "
            f"({resp.headers.get('Content-Type')})"
        )
    try:
        data = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"FARS non-JSON response for {year}: {exc}") from exc

    results = data.get("Results") if isinstance(data, dict) else None
    if not results:
        return []
    # Results is typically a list whose first element is the list of records.
    if isinstance(results, list) and results and isinstance(results[0], list):
        return [r for r in results[0] if isinstance(r, dict)]
    return [r for r in results if isinstance(r, dict)]


def _records_to_gdf(rows: list[dict], year: int) -> list[dict]:
    """Convert raw FARS rows for a year into cleaned point feature dicts."""
    feats = []
    for rec in rows:
        coords = clean_coords(rec.get("LATITUDE"), rec.get("LONGITUD"))
        if coords is None:
            continue
        lat, lon = coords
        peds = _peds_value(rec)
        try:
            fatals = int(float(rec.get("FATALS", 0) or 0))
        except (TypeError, ValueError):
            fatals = 0
        feats.append(
            {
                "case_year": year,
                "fatals": fatals,
                "peds": peds if peds is not None else -1,
                "county": "Westchester",
                "lat": lat,
                "lon": lon,
                "ped_involved": bool(peds and peds > 0),
                "geometry": Point(lon, lat),
            }
        )
    return feats


def fetch_all(years=YEARS) -> tuple[gpd.GeoDataFrame, dict]:
    """Fetch and clean all years. Returns (GeoDataFrame, per-year stats).

    On any per-year failure the year is skipped (logged) so a single bad year
    or a full block degrades gracefully to an empty GeoDataFrame.
    """
    all_feats: list[dict] = []
    stats: dict = {"per_year": {}, "blocked": False, "ped_field_present": False}
    for year in years:
        try:
            rows = fetch_year(year)
        except requests.RequestException as exc:
            print(f"  {year}: network error ({exc}) -- skipping")
            stats["per_year"][year] = {"raw": 0, "valid": 0, "error": str(exc)}
            stats["blocked"] = True
            continue
        except RuntimeError as exc:
            print(f"  {year}: blocked/non-JSON ({exc}) -- skipping")
            stats["per_year"][year] = {"raw": 0, "valid": 0, "error": str(exc)}
            stats["blocked"] = True
            continue

        if rows and _peds_value(rows[0]) is not None:
            stats["ped_field_present"] = True
        feats = _records_to_gdf(rows, year)
        all_feats.extend(feats)
        stats["per_year"][year] = {"raw": len(rows), "valid": len(feats)}
        print(f"  {year}: {len(rows)} raw -> {len(feats)} with valid coords")
        time.sleep(0.5)  # be polite

    cols = ["case_year", "fatals", "peds", "county", "lat", "lon",
            "ped_involved", "geometry"]
    if all_feats:
        # If any year exposed a pedestrian field, restrict to ped-involved
        # crashes; otherwise keep all fatal crashes (best-effort flag).
        gdf = gpd.GeoDataFrame(all_feats, crs="EPSG:4326")
        if stats["ped_field_present"]:
            before = len(gdf)
            gdf = gdf[gdf["ped_involved"]].reset_index(drop=True)
            print(f"  ped field present: filtered {before} -> {len(gdf)} "
                  f"pedestrian-involved crashes")
        gdf = gdf[cols]
    else:
        gdf = gpd.GeoDataFrame(
            pd.DataFrame(columns=cols), geometry="geometry", crs="EPSG:4326"
        )
    return gdf, stats


def _to_wsl_path(p: Path) -> str:
    """Convert a Windows absolute path to its /mnt/<drive>/... WSL form."""
    p = Path(p).resolve()
    posix = p.as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def build_tiles(empty: bool = False) -> bool:
    """Tile ped_crashes.geojson to PMTiles (layer ``crashes``) via WSL.

    Uses -r1 / no drop so every sparse crash point survives all zooms.
    Returns True on success.

    tippecanoe cannot write a valid PMTiles archive from a FeatureCollection
    with zero features (it emits a malformed file with no magic number). When
    ``empty`` is True we therefore tile a single placeholder point (tagged
    ``placeholder=true``, off-map at lat/lon 0... actually a Westchester
    centroid so it is in-bounds but flagged) so the ``crashes`` layer and
    archive exist for the frontend; the frontend filters ``placeholder``.
    """
    from subprocess import run, CalledProcessError

    PMTILES_OUT.parent.mkdir(parents=True, exist_ok=True)
    src = GEOJSON_OUT
    if empty:
        # Tile a flagged placeholder so the archive/layer is valid.
        src = GEOJSON_OUT.with_name("_crashes_placeholder.geojson")
        src.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {
                                "placeholder": True,
                                "ped_involved": False,
                                "case_year": -1,
                            },
                            "geometry": {
                                "type": "Point",
                                # Westchester County centroid, clearly flagged.
                                "coordinates": [-73.7558, 41.1220],
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
    # NOTE: explicit min/max zoom are set, so we do NOT pass -zg (guess
    # maxzoom). -zg requires >=2 distinct feature locations and would abort on
    # the single-point placeholder used for the empty fallback.
    cmd = [
        "wsl", "tippecanoe",
        "--minimum-zoom=8",
        "--maximum-zoom=14",
        "-l", "crashes",
        "-r1",
        "--cluster-distance=0",
        "--force",
        "-o", _to_wsl_path(PMTILES_OUT),
        _to_wsl_path(src),
    ]
    try:
        run(cmd, check=True)
        return True
    except (CalledProcessError, FileNotFoundError) as exc:
        print(f"  tippecanoe failed: {exc}")
        return False
    finally:
        if empty and src.exists():
            src.unlink()


def _write_empty_geojson() -> None:
    """Write a valid empty FeatureCollection so the frontend layer exists."""
    GEOJSON_OUT.write_text(
        json.dumps({"type": "FeatureCollection", "features": []}),
        encoding="utf-8",
    )


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    print(f"Fetching FARS pedestrian/fatal crashes for Westchester "
          f"(state={STATE_FIPS}, county={COUNTY_FIPS}), years {YEARS}")
    gdf, stats = fetch_all()

    cols = ["case_year", "fatals", "peds", "county", "lat", "lon",
            "ped_involved", "geometry"]

    # Always write a parquet (possibly empty-schema) for provenance.
    if len(gdf):
        gdf.to_parquet(PARQUET_OUT, compression="zstd")
        gdf.to_file(GEOJSON_OUT, driver="GeoJSON")
        print(f"Wrote {len(gdf)} crash points -> {PARQUET_OUT.name}, "
              f"{GEOJSON_OUT.name}")
    else:
        # Empty but valid: parquet with the right schema, empty GeoJSON FC.
        empty = gpd.GeoDataFrame(
            pd.DataFrame(columns=cols), geometry="geometry", crs="EPSG:4326"
        )
        empty.to_parquet(PARQUET_OUT, compression="zstd")
        _write_empty_geojson()
        why = "FARS API blocked/unreachable" if stats["blocked"] else "no records"
        print(f"No crash points ({why}); wrote empty-but-valid "
              f"{PARQUET_OUT.name} + {GEOJSON_OUT.name}")

    ok = build_tiles(empty=(len(gdf) == 0))
    if ok:
        print(f"Wrote {PMTILES_OUT} "
              f"({PMTILES_OUT.stat().st_size / 1024:.1f} KB)")
    else:
        print("PMTiles not built (tippecanoe unavailable).")


if __name__ == "__main__":
    main()
