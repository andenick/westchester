#!/usr/bin/env python3
"""
Phase 0 / Task 0.4 — Smoke test PMTiles HTTP Range serving.

Spins up a local ThreadingHTTPServer on 0.0.0.0:<port> serving the
webmap data directory, then exercises:

  1. HEAD requests against each PMTiles file (expect 200 + Accept-Ranges: bytes).
  2. Range GET requests for the first 1024 bytes (expect 206 + Content-Range
     + Content-Length: 1024). The first 127 bytes are the PMTiles v3 header
     which must start with the magic bytes "PMTiles" -- we verify this too.
  3. A `pmtiles tile` round-trip from inside WSL against the Windows host
     binding, at three zooms covering Westchester (z=10/12/14). Each tile
     .pbf is written to a tmp dir and its size logged.

Foreground from the harness's perspective: the HTTP server runs in a
Python daemon thread, the test runs in the main thread, and the server is
shut down on exit. No background subprocess management.

Tile coords (Westchester, lat=41.05, lng=-73.78):
  z=10 -> 302/383
  z=12 -> 1208/1534
  z=14 -> 4834/6139

Usage:
    python Technical/scripts/smoke_test_pmtiles.py [--port 8765] [--keep-tiles]

Exit code: 0 on PASS, 1 on FAIL.
"""

from __future__ import annotations

import argparse
import http.client
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

# Repository layout: this file lives at Technical/scripts/smoke_test_pmtiles.py
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "Technical" / "src" / "webmap" / "public" / "data"

PMTILES_FILES = [
    "westchester-sidewalks.pmtiles",
    "ny-metro-basemap.pmtiles",
]

# (zoom, x, y) tiles that should contain Westchester data.
TILE_COORDS = [(10, 302, 383), (12, 1208, 1534), (14, 4834, 6139)]


# ----- HTTP server -------------------------------------------------------- #


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Range-aware SimpleHTTPRequestHandler.

    Python's stdlib SimpleHTTPRequestHandler does NOT implement HTTP/1.1
    Range requests (long-standing missing feature; see CPython gh-31858).
    PMTiles -- and any production CDN-style serving -- require Range. We
    add minimal single-range support here ("bytes=start-end" / "bytes=start-"
    / "bytes=-suffix") and advertise it via Accept-Ranges on every response.
    """

    def log_message(self, format, *args):  # noqa: A002
        return

    def end_headers(self) -> None:
        # Advertise Range support for every response (cheap; matches CDN behavior).
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def send_head(self):
        # If no Range header, fall back to stdlib behavior.
        range_header = self.headers.get("Range")
        if not range_header:
            return super().send_head()

        path = self.translate_path(self.path)
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404, "File not found")
            return None

        try:
            fs = os.fstat(f.fileno())
            file_size = fs.st_size
            start, end = _parse_range(range_header, file_size)
            if start is None:
                # Malformed -> stdlib will 200 the full file; better to 416 explicitly.
                f.close()
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            length = end - start + 1
            self.send_response(206)
            ctype = self.guess_type(path)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
            self.send_header("Last-Modified", self.date_time_string(fs.st_mtime))
            self.end_headers()
            f.seek(start)
            return _LimitedReader(f, length)
        except Exception:
            f.close()
            raise


class _LimitedReader:
    """Read at most `length` bytes from `f`, then EOF. http.server's copyfile
    uses shutil.copyfileobj which reads until EOF -- we provide that semantics."""

    def __init__(self, f, length: int):
        self._f = f
        self._remaining = length

    def read(self, n: int = -1) -> bytes:
        if self._remaining <= 0:
            return b""
        if n < 0 or n > self._remaining:
            n = self._remaining
        data = self._f.read(n)
        self._remaining -= len(data)
        return data

    def close(self) -> None:
        try:
            self._f.close()
        except Exception:
            pass


def _parse_range(header: str, file_size: int):
    """Parse a single-range Range header. Returns (start, end) inclusive, or
    (None, None) on malformed/multi-range/unsatisfiable input."""
    if not header.startswith("bytes="):
        return None, None
    spec = header[len("bytes="):].strip()
    if "," in spec:
        return None, None  # multi-range not supported
    if "-" not in spec:
        return None, None
    a, b = spec.split("-", 1)
    a, b = a.strip(), b.strip()
    if a == "" and b == "":
        return None, None
    if a == "":
        # suffix: last N bytes
        try:
            suffix = int(b)
        except ValueError:
            return None, None
        if suffix <= 0:
            return None, None
        start = max(0, file_size - suffix)
        end = file_size - 1
    elif b == "":
        try:
            start = int(a)
        except ValueError:
            return None, None
        end = file_size - 1
    else:
        try:
            start = int(a)
            end = int(b)
        except ValueError:
            return None, None
    if start < 0 or start >= file_size or end < start:
        return None, None
    end = min(end, file_size - 1)
    return start, end


class _ThreadedServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_server(directory: Path, port: int) -> _ThreadedServer:
    handler = lambda *a, **kw: _QuietHandler(*a, directory=str(directory), **kw)  # noqa: E731
    server = _ThreadedServer(("0.0.0.0", port), handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    # Give it a moment to bind.
    for _ in range(20):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            conn.request("HEAD", "/")
            conn.getresponse().read()
            conn.close()
            return server
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"server failed to start on port {port}")


# ----- HTTP probes -------------------------------------------------------- #


@dataclass
class HeadResult:
    filename: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return (
            self.status == 200
            and self.headers.get("accept-ranges", "").lower() == "bytes"
            and int(self.headers.get("content-length", "0")) > 0
        )


@dataclass
class RangeResult:
    filename: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body_len: int = 0
    magic_ok: bool = False

    @property
    def ok(self) -> bool:
        return (
            self.status == 206
            and self.body_len == 1024
            and "content-range" in {k.lower() for k in self.headers}
            and self.magic_ok
        )


def head(port: int, filename: str) -> HeadResult:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("HEAD", f"/{filename}")
    resp = conn.getresponse()
    hdrs = {k.lower(): v for k, v in resp.getheaders()}
    result = HeadResult(filename=filename, status=resp.status, headers=hdrs)
    resp.read()
    conn.close()
    return result


def range_get(port: int, filename: str) -> RangeResult:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", f"/{filename}", headers={"Range": "bytes=0-1023"})
    resp = conn.getresponse()
    hdrs = {k.lower(): v for k, v in resp.getheaders()}
    body = resp.read()
    conn.close()
    # PMTiles v3 spec: first 7 bytes are the ASCII magic "PMTiles".
    magic_ok = body[:7] == b"PMTiles"
    return RangeResult(
        filename=filename,
        status=resp.status,
        headers=hdrs,
        body_len=len(body),
        magic_ok=magic_ok,
    )


# ----- pmtiles CLI round-trip -------------------------------------------- #


def running_in_wsl() -> bool:
    """Detect whether this process is running inside a WSL distro."""
    if sys.platform != "linux":
        return False
    try:
        with open("/proc/version", "r") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def tile_fetcher_host_ip(port: int) -> tuple[str, list[str]]:
    """Return (host_ip, cmd_prefix) for invoking `pmtiles tile`.

    - On Linux/WSL the server and the `pmtiles` CLI are in the same network
      namespace, so 127.0.0.1 works and no `wsl` prefix is needed.
    - On Windows the server is on the host and `pmtiles` lives in WSL2; WSL2
      reaches the host via the default-gateway IP, BUT Windows Defender
      Firewall blocks inbound from the WSL vNIC by default. We try the
      gateway and a couple of fallbacks; first that succeeds wins.
    """
    if sys.platform != "win32":
        return "127.0.0.1", []

    # Try, in order: localhost (works with WSL2 mirrored networking),
    # the default gateway (NAT'd networking), and 'host.docker.internal'
    # (added by Docker Desktop, sometimes by WSL).
    candidates: list[str] = []
    gw = subprocess.run(
        ["wsl", "-e", "bash", "-c", "ip route show default | awk '{print $3}'"],
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()
    if gw:
        candidates.append(gw[0].strip())
    candidates.extend(["127.0.0.1", "host.docker.internal"])

    for ip in candidates:
        # 2-second probe with curl from WSL.
        probe = subprocess.run(
            ["wsl", "-e", "bash", "-c",
             f"curl -s -o /dev/null --max-time 2 -w '%{{http_code}}' "
             f"http://{ip}:{port}/"],
            capture_output=True, text=True,
        )
        code = probe.stdout.strip()
        if code and code != "000" and code != "":
            return ip, ["wsl", "-e", "bash", "-c"]
    raise RuntimeError(
        "Windows: could not reach Python http.server from WSL on any of "
        f"{candidates}. Likely Windows Firewall is blocking inbound on "
        f"port {port}. Rerun this script INSIDE WSL "
        f"(`wsl python3 Technical/scripts/smoke_test_pmtiles.py`) so the "
        "server and `pmtiles` CLI share a network namespace."
    )


@dataclass
class TileFetch:
    filename: str
    zoom: int
    x: int
    y: int
    pbf_bytes: int
    pbf_path: str
    ok: bool


def fetch_tile(host_ip: str, port: int, filename: str,
               zoom: int, x: int, y: int, out_dir: Path,
               use_wsl: bool) -> TileFetch:
    out_path = out_dir / f"{Path(filename).stem}_z{zoom}_x{x}_y{y}.pbf"
    url = f"http://{host_ip}:{port}/{filename}"
    if use_wsl:
        wsl_out_path = subprocess.run(
            ["wsl", "-e", "wslpath", "-a", str(out_path)],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        cmd = ["wsl", "-e", "bash", "-c",
               f"pmtiles tile '{url}' {zoom} {x} {y} > '{wsl_out_path}'"]
    else:
        cmd = ["bash", "-c",
               f"pmtiles tile '{url}' {zoom} {x} {y} > '{out_path}'"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    size = out_path.stat().st_size if out_path.exists() else 0
    # Sidewalks layer is z9-z15; basemap is z0-z15. A tile that hits the
    # extent should be non-empty (>0 bytes); an "interesting" sidewalk tile
    # at z14 over Westchester proper should be > 100 bytes.
    ok = proc.returncode == 0 and size > 0
    return TileFetch(
        filename=filename, zoom=zoom, x=x, y=y,
        pbf_bytes=size, pbf_path=str(out_path), ok=ok,
    )


# ----- Reporting --------------------------------------------------------- #


def build_report(heads: list[HeadResult],
                 ranges: list[RangeResult],
                 tiles: list[TileFetch],
                 file_sizes: dict[str, int],
                 port: int,
                 host_ip: str) -> str:
    from datetime import datetime, timezone
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    def yn(b: bool) -> str:
        return "PASS" if b else "FAIL"

    lines: list[str] = []
    lines.append("# Phase 0 / Task 0.4 — PMTiles HTTP Range Smoke Test")
    lines.append("")
    lines.append(f"**Date:** {ts}  ")
    lines.append(f"**Server:** Python `http.server.ThreadingHTTPServer` on `0.0.0.0:{port}`  ")
    lines.append(f"**Tile-fetcher host IP (for `pmtiles tile`):** `{host_ip}`  ")
    lines.append(f"**Data dir:** `Technical/src/webmap/public/data/`")
    lines.append("")

    lines.append("## File sizes")
    lines.append("")
    lines.append("| File | Size (bytes) | Size (MB) |")
    lines.append("|------|-------------:|----------:|")
    for fn, sz in file_sizes.items():
        lines.append(f"| `{fn}` | {sz:,} | {sz / 1024 / 1024:.1f} |")
    lines.append("")

    lines.append("## HEAD responses")
    lines.append("")
    lines.append("Expected: `200 OK`, `Accept-Ranges: bytes`, non-zero `Content-Length`.")
    lines.append("")
    lines.append("| File | Status | Accept-Ranges | Content-Length | Content-Type | Result |")
    lines.append("|------|-------:|---------------|---------------:|--------------|:------:|")
    for h in heads:
        lines.append(
            f"| `{h.filename}` | {h.status} | "
            f"`{h.headers.get('accept-ranges', '—')}` | "
            f"{h.headers.get('content-length', '—')} | "
            f"`{h.headers.get('content-type', '—')}` | {yn(h.ok)} |"
        )
    lines.append("")

    lines.append("## Range responses (`Range: bytes=0-1023`)")
    lines.append("")
    lines.append("Expected: `206 Partial Content`, `Content-Length: 1024`, "
                 "`Content-Range` header present, body starts with PMTiles magic `PMTiles`.")
    lines.append("")
    lines.append("| File | Status | Content-Range | Body bytes | Magic OK | Result |")
    lines.append("|------|-------:|---------------|-----------:|:--------:|:------:|")
    for r in ranges:
        lines.append(
            f"| `{r.filename}` | {r.status} | "
            f"`{r.headers.get('content-range', '—')}` | "
            f"{r.body_len} | {yn(r.magic_ok)} | {yn(r.ok)} |"
        )
    lines.append("")

    lines.append("## `pmtiles tile` round-trip")
    lines.append("")
    lines.append(f"For each (zoom, x, y), `pmtiles tile http://{host_ip}:{port}/<file> "
                 "z x y` was invoked and its stdout captured. Sidewalks layer covers "
                 "z9-z15; basemap covers z0-z15.")
    lines.append("")
    lines.append("Tile coordinates were computed for `lat=41.05, lng=-73.78` "
                 "(central Westchester) using the standard Slippy-Map formula.")
    lines.append("")
    lines.append("| File | Zoom | X | Y | .pbf bytes | Result |")
    lines.append("|------|-----:|--:|--:|-----------:|:------:|")
    for t in tiles:
        lines.append(
            f"| `{t.filename}` | {t.zoom} | {t.x} | {t.y} | "
            f"{t.pbf_bytes:,} | {yn(t.ok)} |"
        )
    lines.append("")

    all_ok = (all(h.ok for h in heads)
              and all(r.ok for r in ranges)
              and all(t.ok for t in tiles))

    lines.append("## Conclusion")
    lines.append("")
    if all_ok:
        lines.append("**PASS** — Both PMTiles files are servable via static HTTP with "
                     "byte-range requests. The PMTiles JS protocol plugin used by "
                     "MapLibre will be able to fetch tiles in production. Round-trip "
                     "via the `pmtiles` CLI confirms tile bytes are returned correctly "
                     "for the expected Westchester coverage at z10/z12/z14.")
    else:
        lines.append("**FAIL** — see table rows marked FAIL above.")
    lines.append("")
    lines.append("### Caveats")
    lines.append("")
    lines.append("- The local Python `http.server` is for development only. Production "
                 "will use a CDN / static-host (Cloudflare, GitHub Pages with the "
                 "PMTiles plugin's Range support, S3 + CloudFront, etc.). All such "
                 "hosts support `Range: bytes=...` by default.")
    lines.append("- A zero-byte .pbf at a given (z, x, y) does NOT indicate failure if "
                 "the tile genuinely contains no features (e.g. ocean tile in the "
                 "sidewalks layer). Our chosen coords sit over central Westchester so "
                 "both layers return non-empty tiles.")
    lines.append("- Python's stdlib `http.server.SimpleHTTPRequestHandler` does NOT "
                 "implement HTTP/1.1 Range requests out of the box (long-standing "
                 "missing feature; see CPython gh-31858). This script adds a minimal "
                 "single-range handler in `_QuietHandler` so the smoke test exercises "
                 "real Range semantics. Production CDNs (Cloudflare, S3+CloudFront, "
                 "GitHub Pages via the PMTiles plugin) handle Range natively.")
    lines.append("- On Windows, the script must be run **inside WSL** "
                 "(`wsl python3 Technical/scripts/smoke_test_pmtiles.py`) so the "
                 "Python server and the `pmtiles` CLI share a network namespace. "
                 "Running the Python server on the Windows side and reaching it "
                 "from WSL2 via the default-gateway IP is blocked by Windows "
                 "Defender Firewall by default — confirmed during this task. "
                 "The script auto-detects the environment and picks the right host "
                 "and invocation mode.")
    lines.append("")

    return "\n".join(lines)


# ----- Main -------------------------------------------------------------- #


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--keep-tiles", action="store_true",
                        help="Keep the tmp .pbf files for inspection.")
    parser.add_argument("--report",
                        default=str(REPO_ROOT / "Technical" / "docs" / "phase0-smoke-test.md"),
                        help="Path to write the markdown report.")
    args = parser.parse_args()

    if not DATA_DIR.is_dir():
        print(f"FATAL: data dir not found: {DATA_DIR}", file=sys.stderr)
        return 1
    for fn in PMTILES_FILES:
        if not (DATA_DIR / fn).is_file():
            print(f"FATAL: missing PMTiles file: {DATA_DIR / fn}", file=sys.stderr)
            return 1

    file_sizes = {fn: (DATA_DIR / fn).stat().st_size for fn in PMTILES_FILES}

    print(f"[smoke] starting server on 0.0.0.0:{args.port} serving {DATA_DIR}")
    server = start_server(DATA_DIR, args.port)

    try:
        host_ip, _ = tile_fetcher_host_ip(args.port)
        use_wsl = sys.platform == "win32"
        print(f"[smoke] tile fetcher host IP: {host_ip} (use_wsl={use_wsl})")

        heads: list[HeadResult] = []
        ranges: list[RangeResult] = []
        for fn in PMTILES_FILES:
            h = head(args.port, fn)
            print(f"[smoke] HEAD {fn}: {h.status} accept-ranges="
                  f"{h.headers.get('accept-ranges', '?')} "
                  f"content-length={h.headers.get('content-length', '?')}")
            heads.append(h)
            r = range_get(args.port, fn)
            print(f"[smoke] GET (Range 0-1023) {fn}: {r.status} "
                  f"content-range={r.headers.get('content-range', '?')} "
                  f"body={r.body_len}B magic_ok={r.magic_ok}")
            ranges.append(r)

        tmp_dir = Path(tempfile.mkdtemp(prefix="pmtiles-smoke-"))
        print(f"[smoke] writing tile .pbf files to {tmp_dir}")
        tiles: list[TileFetch] = []
        for fn in PMTILES_FILES:
            for (z, x, y) in TILE_COORDS:
                t = fetch_tile(host_ip, args.port, fn, z, x, y, tmp_dir, use_wsl)
                print(f"[smoke] tile {fn} z={z} x={x} y={y}: {t.pbf_bytes}B "
                      f"-> {t.pbf_path} ({'OK' if t.ok else 'FAIL'})")
                tiles.append(t)

        report = build_report(heads, ranges, tiles, file_sizes, args.port, host_ip)
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
        print(f"[smoke] report written to {report_path}")

        all_ok = (all(h.ok for h in heads)
                  and all(r.ok for r in ranges)
                  and all(t.ok for t in tiles))

        if not args.keep_tiles:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        else:
            print(f"[smoke] keeping tiles at {tmp_dir}")

        print("[smoke] " + ("PASS" if all_ok else "FAIL"))
        return 0 if all_ok else 1
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
