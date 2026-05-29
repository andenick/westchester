#!/usr/bin/env bash
# Build a NY-metro basemap clip from a Protomaps daily build.
#
# pmtiles extract streams the remote planet PMTiles via HTTP range requests
# and writes only the bbox-clipped subset locally. No need to download the
# full ~135 GB planet file.
#
# Usage (from project root, inside WSL):
#   bash Technical/src/etl/build_basemap.sh [DAILY_URL] [OUT_PATH]
#
# Or from Windows:
#   wsl bash Technical/src/etl/build_basemap.sh
#
# Defaults to the 2026-05-28 Protomaps daily build. Override the URL arg with
# a more recent build from https://build.protomaps.com/ if needed.

set -euo pipefail

DAILY="${1:-https://build.protomaps.com/20260528.pmtiles}"
OUT="${2:-Technical/src/webmap/public/data/ny-metro-basemap.pmtiles}"

# BBOX: -74.6,40.7,-73.4,41.6
# Covers NYC + Westchester County + lower Hudson Valley + Long Island Sound.
BBOX="-74.6,40.7,-73.4,41.6"

mkdir -p "$(dirname "$OUT")"

echo "Extracting NY-metro clip"
echo "  source: $DAILY"
echo "  output: $OUT"
echo "  bbox:   $BBOX"
echo "  maxzoom: 15"
echo

pmtiles extract "$DAILY" "$OUT" --bbox="$BBOX" --maxzoom=15

echo
echo "Wrote $OUT ($(du -h "$OUT" | cut -f1))"
