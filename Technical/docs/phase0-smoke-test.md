# Phase 0 / Task 0.4 — PMTiles HTTP Range Smoke Test

**Date:** 2026-05-28 17:29:17 UTC  
**Server:** Python `http.server.ThreadingHTTPServer` on `0.0.0.0:8765`  
**Tile-fetcher host IP (for `pmtiles tile`):** `127.0.0.1`  
**Data dir:** `Technical/src/webmap/public/data/`

## File sizes

| File | Size (bytes) | Size (MB) |
|------|-------------:|----------:|
| `westchester-sidewalks.pmtiles` | 14,879,875 | 14.2 |
| `ny-metro-basemap.pmtiles` | 181,200,673 | 172.8 |

## HEAD responses

Expected: `200 OK`, `Accept-Ranges: bytes`, non-zero `Content-Length`.

| File | Status | Accept-Ranges | Content-Length | Content-Type | Result |
|------|-------:|---------------|---------------:|--------------|:------:|
| `westchester-sidewalks.pmtiles` | 200 | `bytes` | 14879875 | `application/octet-stream` | PASS |
| `ny-metro-basemap.pmtiles` | 200 | `bytes` | 181200673 | `application/octet-stream` | PASS |

## Range responses (`Range: bytes=0-1023`)

Expected: `206 Partial Content`, `Content-Length: 1024`, `Content-Range` header present, body starts with PMTiles magic `PMTiles`.

| File | Status | Content-Range | Body bytes | Magic OK | Result |
|------|-------:|---------------|-----------:|:--------:|:------:|
| `westchester-sidewalks.pmtiles` | 206 | `bytes 0-1023/14879875` | 1024 | PASS | PASS |
| `ny-metro-basemap.pmtiles` | 206 | `bytes 0-1023/181200673` | 1024 | PASS | PASS |

## `pmtiles tile` round-trip

For each (zoom, x, y), `pmtiles tile http://127.0.0.1:8765/<file> z x y` was invoked and its stdout captured. Sidewalks layer covers z9-z15; basemap covers z0-z15.

Tile coordinates were computed for `lat=41.05, lng=-73.78` (central Westchester) using the standard Slippy-Map formula.

| File | Zoom | X | Y | .pbf bytes | Result |
|------|-----:|--:|--:|-----------:|:------:|
| `westchester-sidewalks.pmtiles` | 10 | 302 | 383 | 428,900 | PASS |
| `westchester-sidewalks.pmtiles` | 12 | 1208 | 1534 | 127,667 | PASS |
| `westchester-sidewalks.pmtiles` | 14 | 4834 | 6139 | 21,812 | PASS |
| `ny-metro-basemap.pmtiles` | 10 | 302 | 383 | 64,386 | PASS |
| `ny-metro-basemap.pmtiles` | 12 | 1208 | 1534 | 35,629 | PASS |
| `ny-metro-basemap.pmtiles` | 14 | 4834 | 6139 | 25,969 | PASS |

## Conclusion

**PASS** — Both PMTiles files are servable via static HTTP with byte-range requests. The PMTiles JS protocol plugin used by MapLibre will be able to fetch tiles in production. Round-trip via the `pmtiles` CLI confirms tile bytes are returned correctly for the expected Westchester coverage at z10/z12/z14.

### Caveats

- The local Python `http.server` is for development only. Production will use a CDN / static-host (Cloudflare, GitHub Pages with the PMTiles plugin's Range support, S3 + CloudFront, etc.). All such hosts support `Range: bytes=...` by default.
- A zero-byte .pbf at a given (z, x, y) does NOT indicate failure if the tile genuinely contains no features (e.g. ocean tile in the sidewalks layer). Our chosen coords sit over central Westchester so both layers return non-empty tiles.
- Python's stdlib `http.server.SimpleHTTPRequestHandler` does NOT implement HTTP/1.1 Range requests out of the box (long-standing missing feature; see CPython gh-31858). This script adds a minimal single-range handler in `_QuietHandler` so the smoke test exercises real Range semantics. Production CDNs (Cloudflare, S3+CloudFront, GitHub Pages via the PMTiles plugin) handle Range natively.
- On Windows, the script must be run **inside WSL** (`wsl python3 Technical/scripts/smoke_test_pmtiles.py`) so the Python server and the `pmtiles` CLI share a network namespace. Running the Python server on the Windows side and reaching it from WSL2 via the default-gateway IP is blocked by Windows Defender Firewall by default — confirmed during this task. The script auto-detects the environment and picks the right host and invocation mode.
