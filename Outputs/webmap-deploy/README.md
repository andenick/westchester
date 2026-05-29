# Deployment Runbook — Westchester Sidewalk Public Web Map

Turnkey deploy of the static MapLibre + PMTiles site to a self-hosted mini PC,
exposed publicly via Cloudflare Tunnel. Follow top-to-bottom once the hardware
arrives. Authoritative architecture: `Technical/docs/2026-05-28-sidewalk-public-webmap-plan.md`
§4 (computing), §5 (networking), §11 Phase 6, §13 (cost).

The v1 app is **fully static + client-side** — no runtime backend. The FastAPI
service (crowd edits, Phase 5) is future work and ships commented-out in
`docker-compose.yml` / `Caddyfile`.

Files in this directory:

| File | Role |
|------|------|
| `docker-compose.yml` | nginx static-site + Caddy reverse proxy (+ commented future FastAPI) |
| `Caddyfile` | gzip/zstd, security headers, PMTiles cache, /api → 404 (future proxy) |
| `nginx.conf` | static server block; serves `dist/` with Range support for PMTiles |
| `cloudflared-config.example.yml` | tunnel ingress template (fill UUID + domain) |
| `README.md` | this runbook |

---

## DECISIONS STILL NEEDED (resolve before/while deploying)

1. **Domain name** — buy one (~$12/yr), point nameservers at Cloudflare. Candidates:
   `westchester-sidewalks.org`, `walkwestchester.org`, `wcsidewalks.org`. The
   public hostname will be `sidewalks.<your-domain>`.
2. **Phase 5 crowd-edit backend** — whether to add the FastAPI `/api/edits`
   service. It needs **Cloudflare Access** (email magic-link, free ≤50 users) on
   `/edit/*` and a Cloudflare rate-limit rule on `/api/*`. Not required for v1.
3. **Tile2Net GPU** — for the Phase 2 imagery-derived inventory refresh, rent an
   A100-hour on Lambda Labs (~$5/yr, recommended) vs. buying a used 3090
   (~$700 capex + heat + power). Renting wins at this cadence.

---

## 1. Hardware

From plan §4 / §13.

| Item | Recommended | Cost |
|------|-------------|------|
| Mini PC (**recommended**) | **Beelink SER8** — Ryzen 7 8845HS, 32 GB DDR5, 1 TB NVMe (~12 W idle) | $570 |
| UPS (required for 24/7) | CyberPower CP1500AVRLCD or APC Back-UPS Pro BX1500M | $180 |
| Backup drive | USB-C 1 TB SSD (nightly rsync target) | $70 |
| Network | Cat6 patch to router — **do not host over Wi-Fi** | $10 |
| Domain | `.org` first year | $12 |

- **Budget alternative:** Beelink EQ (Intel N150/N200) or used Dell OptiPlex 7060
  Micro (i5-8500T), 16 GB / 500 GB — fine for this single site, no headroom.
- **Power alternative:** Minisforum MS-01 (i9-13900H, 64 GB, dual NVMe + 10 GbE,
  ~$1,100–1,400 kitted) — only worth it if you also pair a NAS / run Proxmox VMs.

**Cost summary (plan §13):** one-time ~$842 (year 1 ~$887); recurring ~$45/yr
(electricity ~$26, domain ~$12, Backblaze B2 ~$1.50, Tile2Net GPU ~$5,
Cloudflare/Tailscale/Tunnel $0).

---

## 2. OS setup (Debian 12 "bookworm")

1. Boot the **Debian 12 netinst** USB. Install with: SSH server only, **no
   desktop**, encrypted LVM root. Create a **non-root user** with sudo.
2. Base packages:
   ```bash
   sudo apt update
   sudo apt install -y ufw fail2ban unattended-upgrades curl git ca-certificates
   ```
3. Enable automatic security updates and a weekly reboot:
   ```bash
   sudo dpkg-reconfigure -plow unattended-upgrades
   # optional: systemd timer for a weekly reboot
   ```
4. **Docker** (official Debian repo — https://docs.docker.com/engine/install/debian/):
   ```bash
   sudo install -m 0755 -d /etc/apt/keyrings
   curl -fsSL https://download.docker.com/linux/debian/gpg | sudo tee /etc/apt/keyrings/docker.asc >/dev/null
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
   sudo apt update && sudo apt install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
   sudo usermod -aG docker "$USER"   # log out/in for group to take effect
   ```
5. **Tailscale** (SSH admin only — no public port 22):
   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   ```
6. **UFW default-deny**, allow only the Tailscale interface:
   ```bash
   sudo ufw default deny incoming
   sudo ufw default allow outgoing
   sudo ufw allow in on tailscale0
   sudo ufw enable
   ```
   The site is NOT exposed via any open inbound port — Caddy binds to
   `127.0.0.1:8080` and cloudflared reaches the internet outbound-only.

---

## 3. Build the site

Build on the dev machine OR on the box (Node 20+). Output is `dist/`.

```bash
cd Technical/src/webmap
npm ci
npm run build      # → Technical/src/webmap/dist/
```

`npm run build` writes `dist/` containing `index.html`, `about.html`,
`methodology.html`, `data.html`, `assets/` (hashed JS/CSS), `robots.txt`, and
**`dist/data/`** — Vite copies `public/data/` into the build, so the served
`dist/` already includes all PMTiles, JSON, and downloads. Serving `dist/` alone
covers everything; no separate data mount is needed.

### Verify the data artifacts are present

`public/data/*.pmtiles` must exist before building (they're gitignored — large
binaries). Expected files under `public/data/` (and therefore `dist/data/`):

```
westchester-sidewalks-v6.pmtiles   (~14 MB — current v6 coverage layer)
westchester-sidewalks.pmtiles      (legacy v5.3 layer, still referenced)
ny-metro-basemap.pmtiles           (~173 MB — Protomaps clip)
overlays-demographics.pmtiles
overlays-equity.pmtiles
overlays-destinations.pmtiles
overlays-crashes.pmtiles
overlays-analysis.pmtiles
municipalities.geojson
stats.json
gap_rates.json
analysis_summary.json
downloads/  (manifest.json, README.md, *.geojson.gz, *.fgb, *.parquet)
```

### Regenerating the data (ETL → tile mapping)

If a tile is missing or stale, regenerate it from `Technical/src/etl/`. Requires
WSL/Linux with `tippecanoe` >= 2.80 and `pmtiles` >= 1.30 on PATH, plus a Python
env with `geopandas` (see `Technical/src/etl/README.md`).

| Tile / artifact | Script that builds it |
|-----------------|-----------------------|
| `westchester-sidewalks-v6.pmtiles` (+ legacy `westchester-sidewalks.pmtiles`) | `build_tiles.py` |
| `ny-metro-basemap.pmtiles` | `build_basemap.sh` (streams a Protomaps daily build, bbox `-74.6,40.7,-73.4,41.6`, maxzoom 15) |
| `municipalities.geojson` | `fetch_municipalities.py` (+ `add_municipality.py` joins muni names) |
| `overlays-demographics.pmtiles` | `fetch_acs_demographics.py` **(needs `CENSUS_API_KEY`)** |
| `overlays-equity.pmtiles` | `fetch_equity_indices.py` (+ `add_tract_coverage.py`) |
| `overlays-destinations.pmtiles` | `fetch_destinations.py` |
| `overlays-crashes.pmtiles` | `fetch_ped_crashes.py` |
| `overlays-analysis.pmtiles`, `gap_rates.json` | `compute_network_analysis.py` |
| `stats.json` | `build_stats.py` |
| `analysis_summary.json` (+ copies `gap_rates.json` into public/data) | `build_analysis_summary.py` |
| `downloads/` (gzipped GeoJSON / FlatGeobuf / Parquet + manifest) | `build_downloads.py` |

**CENSUS_API_KEY (build/ETL time only):** the ACS demographics ETL needs a free
Census API key (https://api.census.gov/data/key_signup.html). Export it before
running `fetch_acs_demographics.py`; it is **never** needed at serve time and is
NOT baked into any runtime config:
```bash
export CENSUS_API_KEY=<your-free-key>
python Technical/src/etl/fetch_acs_demographics.py
```

---

## 4. Deploy

Get the repo onto the box (git clone over Tailscale, or rsync the whole repo
including the built `dist/`). Then:

```bash
cd Outputs/webmap-deploy
docker compose up -d --build
```

Verify locally (over Tailscale SSH):

```bash
curl -s http://localhost:8080 | head        # → HTML (the index page)
curl -I http://localhost:8080/data/westchester-sidewalks-v6.pmtiles
#   → 200 OK, Accept-Ranges: bytes, Cache-Control: public, max-age=86400
curl -r 0-1023 -I http://localhost:8080/data/westchester-sidewalks-v6.pmtiles
#   → 206 Partial Content   (confirms Range support for PMTiles)
```

Caddy listens on `127.0.0.1:8080`; the nginx static-site is internal only.

---

## 5. Cloudflare Tunnel

TLS is terminated at the Cloudflare edge — the box never opens an inbound port.

1. Install cloudflared:
   ```bash
   curl -L --output cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
   sudo dpkg -i cloudflared.deb
   ```
2. Authenticate (browser flow on a workstation reachable via Tailscale):
   ```bash
   cloudflared tunnel login
   ```
3. Create the tunnel (records a UUID + writes `~/.cloudflared/<UUID>.json`):
   ```bash
   cloudflared tunnel create westchester-sidewalks
   ```
4. Install the config, filling in placeholders:
   ```bash
   sudo cp cloudflared-config.example.yml /etc/cloudflared/config.yml
   sudo cp ~/.cloudflared/<UUID>.json /etc/cloudflared/
   sudoedit /etc/cloudflared/config.yml   # set <TUNNEL_UUID> and sidewalks.<YOUR_DOMAIN>
   ```
5. Route DNS + install the service:
   ```bash
   cloudflared tunnel route dns westchester-sidewalks sidewalks.<your-domain>
   sudo cloudflared service install
   ```
6. Verify external access (e.g. from mobile data):
   ```bash
   curl -I https://sidewalks.<your-domain>      # → HTTP/2 200
   ```

---

## 6. Cloudflare hardening (dashboard)

- **WAF Managed Rules** — enable (Free tier).
- **Rate-limit rule** — `/api/*` → 10 requests / 10s / IP (for the future Phase 5
  backend; harmless to set now since /api currently 404s).
- **Bot Fight Mode** — on.
- **Page Rule** — `*<your-domain>/data/*.pmtiles` → Cache Everything, Edge TTL 1
  day. Lets Cloudflare cache PMTiles byte-ranges so the origin serves a fraction
  of traffic on a news spike.

---

## 7. Backups

- **Nightly local rsync to the USB SSD** via a systemd timer:
  ```ini
  # /etc/systemd/system/webmap-backup.service
  [Service]
  Type=oneshot
  ExecStart=/usr/bin/rsync -a --delete /path/to/Westchester2_Final/ /mnt/backup-ssd/Westchester2_Final/
  ```
  ```ini
  # /etc/systemd/system/webmap-backup.timer
  [Timer]
  OnCalendar=*-*-* 03:30:00
  Persistent=true
  [Install]
  WantedBy=timers.target
  ```
  `sudo systemctl enable --now webmap-backup.timer`
- **Weekly offsite** — `rclone` to Backblaze B2 (~20 GB stored, ~$1.50/yr). A
  second systemd timer running `rclone sync` to a B2 remote.

---

## 8. Data refresh cadence

From plan §7 (methodology, "Update cadence"). Re-run the matching ETL, rebuild
the affected tile(s), `npm run build`, and `docker compose up -d --build`.

| Layer | Cadence | Re-run |
|-------|---------|--------|
| OSM road network | Monthly (Geofabrik New York extract) | `build_tiles.py` |
| Authoritative municipal sidewalks | Quarterly check | `merge_authoritative.py` → `build_tiles.py` |
| Tile2Net inference | Annual (after NYS ortho release, late spring) | Phase 2 GPU run → `reconcile_per_class_buffer.py` |
| ACS 5-year | Annual (December release) | `fetch_acs_demographics.py` (`CENSUS_API_KEY`) |
| CEJST / SVI / EJScreen | Per-version bump | `fetch_equity_indices.py` |
| Pedestrian crashes | Annual | `fetch_ped_crashes.py` |
| GTFS (Metro-North, Bee-Line) | Quarterly | `fetch_destinations.py` |
| User-reported corrections | Continuous queue, monthly batch review | Phase 5 (future) |

---

## 9. Cold standby (home-internet outage)

Mirror the built `dist/` to **Cloudflare Pages** (free, deploys from the same git
repo). On a home outage, flip the `sidewalks` CNAME at the Cloudflare dashboard
from the tunnel to the Pages deployment — DNS propagates inside ~60s. Pages
serves the identical static site (it includes `dist/data/`), so the public map
keeps working read-only until the box is back.
