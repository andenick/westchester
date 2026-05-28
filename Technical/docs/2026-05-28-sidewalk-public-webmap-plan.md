# Westchester Sidewalk Public Web Map — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a public-facing, self-hosted interactive sidewalk coverage web map for Westchester County, NY, modeled on the DVRPC Greater Philadelphia Pedestrian Portal, deployed on a mini PC at home via Cloudflare Tunnel.

**Architecture:** Static-first MapLibre GL JS + PMTiles + Caddy + Cloudflare Tunnel on a Debian + Docker Compose mini PC. Existing FastAPI sidecar retained for search, statistics, and crowd-edit submissions. Existing v5.3 sidewalk analysis (60,626 segments, 22.8% &ge;1-side coverage / 8.56% one-side-only — the latter was the historical headline figure but the broader &ge;1-side metric is what planners and grant applications cite; 100%-on-17 ground-truth validated) is the seed dataset; methodology upgrades to a 3-layer hybrid (authoritative municipal + Tile2Net DL + buffer reconciliation) in phase 2.

**Tech Stack:** MapLibre GL JS 4.x · `pmtiles` JS protocol · Protomaps basemap clipped to NY metro · tippecanoe (felt fork) · Caddy 2 · Docker Compose · Debian 12 · cloudflared · FastAPI (existing) · DuckDB-spatial (read-only Parquet) · Python 3.11 · React 19 (retained for embedded dashboard widgets) · Tile2Net (HRNet+OCR semantic segmentation) for inventory refresh · Cloudflare Free WAF · Tailscale (SSH only).

**Reference precedent:** DVRPC Greater Philadelphia Pedestrian Portal — https://walk.dvrpc.org/ (Explore + Edit + Gap Analysis + Priorities, four-app ecosystem). Source repos to study: https://github.com/dvrpc/sidewalk-priorities (GPL-3.0 frontend), https://github.com/dvrpc/sidewalk-priorities-api (FastAPI/PostGIS backend), https://github.com/dvrpc/network-routing (MIT, Pandana-based walksheds).

---

## Table of Contents

1. [Vision & Scope](#1-vision--scope)
2. [Reference Apps to Study](#2-reference-apps-to-study)
3. [Aesthetic & UX Design](#3-aesthetic--ux-design)
4. [Computing Requirements](#4-computing-requirements)
5. [Networking & Public Exposure](#5-networking--public-exposure)
6. [Data Sources & Map Layers](#6-data-sources--map-layers)
7. [Methodology](#7-methodology)
8. [System Architecture](#8-system-architecture)
9. [Feature Inventory](#9-feature-inventory)
10. [File Structure](#10-file-structure)
11. [Implementation Phases](#11-implementation-phases)
    - Phase 0: Bootstrap & Tile Build
    - Phase 1: Static MapLibre Frontend
    - Phase 2: Methodology Upgrade (Hybrid 3-Layer)
    - Phase 3: Equity, Crash, Destination Overlays
    - Phase 4: Gap Analysis + Walksheds (Pandana)
    - Phase 5: Crowd Edit Submissions
    - Phase 6: Mini PC Deployment
    - Phase 7: Public Launch
12. [Risks & Mitigations](#12-risks--mitigations)
13. [Cost Summary](#13-cost-summary)
14. [Open Questions](#14-open-questions)

---

## 1. Vision & Scope

A free, public web map at `sidewalks.westchester.<your-domain>` that lets residents, planners, journalists, and grant writers:

- See, at any zoom, which Westchester County road segments have sidewalks on neither / one / both sides, with a 3-class diverging color scale.
- Inspect any segment (click → sidebar): coverage %, segment length, functional class, nearest transit stop / school, demographics of the block group it falls in, equity flags, recent pedestrian crash count.
- Toggle overlays for demographics (ACS, CDC SVI, EJScreen, CEJST Justice40), pedestrian crashes (NYS DOT, NHTSA FARS), destinations (K-12 schools, Metro-North + Bee-Line stops, parks, hospitals, supermarkets, food deserts).
- Run pre-computed analyses: gaps within ¼-mile of transit stops, gaps within ½-mile of schools, sidewalk-network walksheds around rail stations, "islands of connectivity."
- Filter by municipality (48 polygons) and coverage class.
- Report errors via a simple form (queued for review, no auto-merge).
- Download the underlying data as GeoJSON / FlatGeobuf / Shapefile / Parquet under an open license (ODbL-compatible).

The scope is *Westchester County* only. NYC border edges may be surfaced via NYC Open Data for context but are not the responsibility of this app.

**Out of scope:** real-time pedestrian counters, parking, traffic-signal timing, bike infrastructure as primary view (Bee-Line + Metro-North stops appear as destinations only), routing for individual trips.

---

## 2. Reference Apps to Study

Open these in a browser before designing screens. Each URL is a live screenshot we mimic.

### DVRPC ecosystem (primary reference)
| App | URL | What to study |
|-----|-----|--------------|
| Portal landing | https://walk.dvrpc.org/ | Hero illustration, 3 CTA tiles (View / Edit / Analyze), brand palette, email signup pattern |
| Explore (read-only map) | https://www2.dvrpc.org/asp/dvrpcwalk/explore | Sidebar attribute popups, layer toggles, NearMap aerial basemap toggle, Google Street View embed, attribute schemas for sidewalks/crosswalks/ramps |
| Edit (crowd) | https://www.dvrpc.org/asp/dvrpcwalk/edit | Editor login, propose-feature UX, monthly merge workflow |
| Gap Analysis Explorer | https://www.dvrpc.org/webmaps/sidewalk-gaps/ | 3-class gap legend, walk-time-to-transit + walk-time-to-school, rail walksheds, islands of connectivity |
| Priorities (Montco case study) | https://www.dvrpc.org/webmaps/sidewalk-priorities/ | Two-way click interaction (destination ↔ gap), bar-chart sidebar, dropdown destination filter |
| Help docs (attribute schemas) | https://walk.dvrpc.org/help/explore/ | Field definitions to mirror in our schema |
| About / methodology | https://walk.dvrpc.org/about/ | Methodology page structure; links to Century Engineering methodology PDF |
| NJDOT case study (screenshots) | https://www.njdottechtransfer.net/2020/03/05/dvrpcs-sidewalk-inventory-and-crowdsourcing-platform/ | Full-app screenshots embedded; useful for visual reference |
| RTC presentation | https://www.dvrpc.org/walk/pdf/2017-07-11_rtc_presentation-dvrpcsidewalkinventory.pdf | Original scoping deck (1.1 MB PDF) |

### Comparable precedents (selective borrowing)
| Precedent | URL | What it adds beyond DVRPC |
|-----------|-----|---------------------------|
| NYC Planimetric Sidewalk | https://data.cityofnewyork.us/City-Government/Sidewalk/vfx9-tbb6 | **Polygon** sidewalk geometry (not just centerlines) at ±1.25 ft accuracy — gold standard for southern border |
| NYC Sidewalk Widths | https://opendata.cityofnewyork.us/projects/sidewalk-widths-nyc/ | Per-segment width attribute (ADA relevance) |
| Boston Sidewalk Inventory | https://bostonopendata-boston.opendata.arcgis.com/maps/boston::sidewalk-inventory | Field-collected condition rating since 2014 |
| Project Sidewalk (UW) | https://makeabilitylab.cs.washington.edu/project/sidewalk/ · https://sidewalk-sea.cs.washington.edu | Gamified Street View labeling for accessibility (curb ramps, surface obstacles) — model for crowd contributions |
| Tile2Net (VIDA-NYU) | https://github.com/VIDA-NYU/tile2net | Open-source HRNet+OCR semantic segmentation from aerials → sidewalk polygons + topological centerlines. Use to *upgrade* our buffer-inferred dataset to imagery-derived geometry |
| Champaign County Sidewalk Explorer | https://ccrpc.gitlab.io/sidewalk-explorer/ | ADA scoring model — UX precedent for showing scored gaps |
| Protomaps reference apps | https://protomaps.com/ | Canonical "PMTiles + MapLibre + nothing else" deployments |

---

## 3. Aesthetic & UX Design

### Brand & color
Mirror DVRPC's "friendly civic" palette, not corporate-GIS.

- **Background:** off-white (`#FAFAF7`) for chrome; soft grey (`#F1F1EE`) for sidebar panels.
- **Brand accent:** Westchester County green (`#1A6B3E` — same hue as westchestergov.com), used for the View CTA tile and primary buttons.
- **Secondary accent:** muted blue (`#2C5F7F`) for editor / data download tile.
- **Tertiary accent:** ochre (`#C77B2B`) for "Analyze" / methodology tile.

### Sidewalk coverage 3-class diverging scale (color-blind safe, Wong palette)
- **No sidewalk (worst):** `#D55E00` (vermilion) — used for "none" / 0–10% coverage
- **One side:** `#E69F00` (orange) — used for 10–75% (one-side or partial both)
- **Both sides (best):** `#009E73` (bluish green) — used for 75–100% both sides
- **Unknown / out of analysis area:** `#CCCCCC` (light grey)

Rationale: Wong 2011 colorblind palette; passes deuteranopia + protanopia simulation. Avoid the green/red default trap.

### Crosswalks & ramps (future phase 5)
- **Crosswalks:** magenta `#CC79A7` (mirrors DVRPC convention) — high contrast against road basemap.
- **Curb ramps:** small circle glyph in `#0072B2` (sky blue) with ring outline.

### Equity & demographic overlays
- **Sequential blue ramp** (`#F7FBFF` → `#08306B`) for percent-based variables (% poverty, % no vehicle, % senior, % disability).
- **Bivariate map** for coverage × CEJST-disadvantaged tracts: 3×3 grid using `cartography` package palette `BlPu7`.
- **Crash density heatmap:** sequential YlOrRd (`#FFFFCC` → `#800026`), additive on top of base.

### Basemap style
**Protomaps "Light" / Positron-equivalent** — muted greys (`#F5F5F2` land, `#EAEAE3` building, `#D5E6E8` water, `#8C8C7A` minor road, `#000000` major road label). Road labels stay on top of pedestrian overlays via MapLibre `'symbol'` layer inserted at `road-label` z-index (DVRPC convention).

### Typography
- **Sans-serif:** Inter (open-source via Google Fonts). Headings 700 weight, body 400.
- **Map labels:** Inter Regular for streets; Inter SemiBold for municipalities.
- **Numerics on dashboards:** tabular numerals (`font-feature-settings: 'tnum'`) so percentages and counts align.

### Layout (desktop ≥1024px)

```
+--------------------------------------------------------------------+
|  [Logo] Westchester Sidewalk Coverage                Nav: About    |
|         ─────────────────────────                          Help    |
|         Data · Methodology · Download                      Contact |
+--------------------+-----------------------------------------------+
|                    |                                               |
|   LEFT SIDEBAR     |              MAP CANVAS                       |
|   (collapsible)    |     +---+                                     |
|                    |     | + |                                     |
|   ┌─ Layers ─┐     |     | − |     [search box top-right]          |
|   ☑ Sidewalks      |     +---+                                     |
|   ☐ Crosswalks     |                                               |
|   ☐ Ramps          |                                               |
|   ☐ Crashes        |                                               |
|   ☐ Schools        |                                               |
|   ☐ Transit        |                                               |
|   ┌─ Filters ─┐    |                                               |
|   Municipality ▼   |                                               |
|   Class ▼          |                                               |
|   ┌─ Stats ─┐      |                                               |
|   Visible: 31,605  |                              ┌─ Legend ─┐    |
|   No cov:   68.7%  |                              No  Some Full   |
|   One side: 12.3%  |                              ░░  ▒▒▒  ▓▓▓   |
|   Both:     19.0%  |                              ─────────────   |
|                    |                                               |
+--------------------+-----------------------------------------------+
|  Coverage by municipality (sparkline chart, collapsible)            |
+--------------------------------------------------------------------+
```

### Layout (mobile <768px)
Sidebar becomes a bottom drawer (Streetlight / Google Maps pattern). Map fills viewport. Layer toggles in a sheet that swipes up.

### Interaction patterns to mirror from DVRPC
- **Click segment → sidebar popup** with attributes (DVRPC Explore convention).
- **Search the map** (free-text, top-right of map canvas, debounced 300ms).
- **Layer transparency sliders** per overlay (DVRPC convention; users can tone down dense layers).
- **Share-via-link** preserving viewport + active layers in URL hash (`#13/41.05/-73.78/sidewalks,schools`).
- **Two-way click** for analysis layers: click destination → highlight nearby gaps; click gap → list affected destinations (DVRPC Priorities convention, phase 4).
- **Print-to-PDF** map view (DVRPC does NOT have this — we add it).

### Accessibility (WCAG 2.1 AA)
- All controls keyboard-navigable; visible focus rings.
- ARIA labels on map controls.
- Color is *never* the sole encoding — coverage class also has a hatched pattern fill for legend, available via a "high contrast" toggle.
- Sidebar copy at min 16px / 1.5 line-height.
- Alt text on legend swatches and chart elements.

---

## 4. Computing Requirements

### Mini PC tiers (mid-2026 pricing)

| Tier | Model | CPU | RAM | Storage | Idle W | Price | Use case |
|------|-------|-----|-----|---------|--------|-------|----------|
| **Budget** | Beelink EQ series (Intel N150 / N200) or used Dell OptiPlex 7060 Micro (i5-8500T) | 4C/4T low-power x86 | 16 GB DDR4/5 | 500 GB NVMe | 6–10 W | $180–280 | Single project only, no headroom |
| **Mid (recommended)** | **Beelink SER8** (Ryzen 7 8845HS) or Minisforum UM870 | 8C/16T Zen 4 | 32 GB DDR5 | 1 TB NVMe | 10–14 W | $500–650 | Sweet spot: this map + 3-4 other home services |
| **Power** | **Minisforum MS-01** (i9-13900H or i5-12600H) | 14–20 cores | 64 GB DDR5 | 2× 2 TB NVMe (mirror) + 10 GbE | 25–29 W | $700–950 barebone, ~$1,100–1,400 kitted | Future-proof: Proxmox + VMs, ECC-like reliability, NAS pairing |

**Pick:** **Beelink SER8 (Ryzen 7 8845HS, 32 GB DDR5, 1 TB NVMe)** at ~$570. Reasoning: 12 W average idle = ~$26/year electricity at Con Edison Westchester rates; 8 Zen 4 cores absorb any future Tile2Net inference runs; 32 GB lets you colocate Immich / Home Assistant / Postgres if needed. The MS-01 is only worth it if you also want 10 GbE for a NAS.

### Required accessories
- **UPS:** CyberPower CP1500AVRLCD or APC Back-UPS Pro BX1500M (~$180) — 24/7 home hosting without one is asking for SSD corruption on a brownout.
- **USB-C SSD (1 TB)** for nightly rsync backup: ~$70.
- **Cat6 patch to router** if Wi-Fi (don't host over Wi-Fi).

### Storage budget
| Asset | Size on disk |
|-------|--------------|
| OS (Debian 12 base + Docker) | ~10 GB |
| MapLibre + JS bundle + static site | ~5 MB |
| `westchester-sidewalks.pmtiles` (60,626 segments, attributes, multiple zoom levels) | ~15–25 MB |
| `westchester-overlays.pmtiles` (block groups, municipalities, schools, transit, crashes) | ~30–50 MB |
| `ny-metro-basemap.pmtiles` (Protomaps clip z0–z15) | ~2–4 GB |
| Authoritative sidewalk GeoJSON (Westchester GeoHub + NYC border) | ~300 MB |
| Tile2Net inference inputs (aerials) + outputs (polygons) | ~50 GB during rebuild, ~500 MB persistent |
| Docker images + logs | ~5 GB |
| Backups (rolling 7-day local + B2) | ~20 GB |
| **Subtotal active** | ~80 GB |

500 GB NVMe is enough; 1 TB gives breathing room. Skip RAID at this scale — backup is cheaper insurance.

### Power & operating cost
- 12 W average × 24 h × 365 d ÷ 1000 = 105 kWh/year
- At $0.25/kWh (Con Edison Westchester typical 2026): **~$26/year**

### OS choice
**Debian 12 "bookworm"** for minimal surprises and a long, boring update cycle. Alternative: Ubuntu Server 24.04 LTS if you prefer newer kernels and snap convenience. **Skip Proxmox** unless you also run other VMs (its overhead is unnecessary for a single static site).

### Container runtime
**Docker Compose** for all services (Caddy + static site + FastAPI + DuckDB). One `docker-compose.yml`, one `git pull && docker compose up -d --build` deploy. cloudflared runs as a systemd unit *outside* Docker for cleaner permissions and restart semantics.

---

## 5. Networking & Public Exposure

**Cloudflare Tunnel + Cloudflare Free WAF.** No port forwarding, no inbound firewall holes, home IP hidden, free DDoS protection, free edge caching of PMTiles ranges.

```
                Internet (public users)
                          |
                          v
   +--------------------------------------------+
   |  Cloudflare Edge (free plan)               |
   |  - DNS, TLS termination                    |
   |  - WAF managed rules                       |
   |  - Rate limit: /api/* → 10 req / 10s / IP  |
   |  - Edge cache of static + PMTiles ranges   |
   |  - Hides home IP                           |
   +--------------------------------------------+
                          |
            cloudflared (outbound TLS only,
            systemd unit on the mini PC)
                          |
                          v
   +--------------------------------------------+
   |  Mini PC (Beelink SER8, Debian + Docker)   |
   |  +--------------------------------------+  |
   |  | Caddy 2 (in-host reverse proxy)      |  |
   |  |  - gzip/brotli, security headers     |  |
   |  |  - /api/* → fastapi:8000             |  |
   |  |  - /* → static-site:80               |  |
   |  +--------------------------------------+  |
   |  | static-site container (nginx:alpine) |  |
   |  |  - index.html, MapLibre bundle       |  |
   |  |  - *.pmtiles served with Range       |  |
   |  |  - *.json, *.parquet (downloads)     |  |
   |  +--------------------------------------+  |
   |  | fastapi container (existing API)     |  |
   |  |  - /api/search, /api/stats           |  |
   |  |  - /api/walksheds (cached)           |  |
   |  |  - /api/edits (submit)               |  |
   |  +--------------------------------------+  |
   +--------------------------------------------+
```

### Domain & DNS
- Domain (~$12/yr): `.org` or `.com`. Examples: `westchester-sidewalks.org`, `wcsidewalks.org`.
- Nameservers → Cloudflare; CNAME `sidewalks` → tunnel UUID.

### Backup public access (cold standby)
Mirror the static site to **Cloudflare Pages** (free, deploys from same git repo). On home outage, flip CNAME at the Cloudflare dashboard — DNS propagates inside 60s.

### SSH access
Tailscale free tier. `tailscale serve` for admin web UIs. No public port 22.

### Cost
- Cloudflare Free plan: $0
- Cloudflare Tunnel: $0
- Tailscale free (≤3 users, 100 devices): $0
- Domain: ~$12/yr
- Backblaze B2 backup of ~20 GB: ~$0.12/mo
- Electricity: ~$26/yr
- **Total recurring: ~$40/year**

---

## 6. Data Sources & Map Layers

### Sidewalk geometry
| Layer | Source | URL | License | Vintage | Format | Phase |
|-------|--------|-----|---------|---------|--------|-------|
| Existing v5.3 buffer-inferred coverage | Project pipeline | `TAYLOR_DELIVERABLES_v5.3/westchester_sidewalk_v5.3.geojson` | Project-internal | 2025-11 | GeoJSON, EPSG:2260 → 4326 | 0 (seed) |
| Westchester County Sidewalks (authoritative) | Westchester GeoHub | https://gis.westchestercountyny.gov + REST `giswww.westchestergov.com/ArcGIS/rest/services/CADWMS/MapServer` | Public | varies by municipality | Esri REST → GeoJSON | 2 |
| Comprehensive sidewalks (existing project layer) | Project pipeline | `Westchester/Technical/data/raw/infrastructure/westchester_sidewalks_comprehensive.geojson` | Project-internal | 2025-11 | GeoJSON | 0 |
| NYC Planimetric Sidewalk (border context) | NYC Open Data | https://data.cityofnewyork.us/City-Government/Sidewalk/vfx9-tbb6 | CC0 | annual | GeoJSON polygons, ±1.25 ft | 3 |
| OSM `sidewalk=*` / `sidewalk:left/right=*` / `footway=sidewalk` | OpenStreetMap | https://overpass-turbo.eu | ODbL | continuous | OSM XML / GeoJSON | 2 |

### Imagery (for Tile2Net DL run, phase 2)
| Layer | Source | URL | Resolution |
|-------|--------|-----|------------|
| NYS Westchester orthos | NYS GIS Clearinghouse | https://gis.ny.gov/westchester-county-orthoimagery-downloads | 6-inch / 1-foot |
| NYS Discover GIS Data | NYS ITS | https://data.gis.ny.gov/datasets/nys-discover-app | varies |
| USGS NAIP (fallback) | USGS | https://earthexplorer.usgs.gov | 1 m, annual |

### Elevation / LiDAR (optional, phase 5)
- **NYS LiDAR Clearinghouse** — https://gis.ny.gov/lidar; FTP bulk at `ftp://ftp.gis.ny.gov/elevation/LIDAR`. Use FileZilla auto-restart for tile-by-tile.

### Road network
- **OSM road network** (already in project; 31,605 segments via Overpass within Westchester admin polygon). Refresh quarterly via Geofabrik New York extract: https://download.geofabrik.de/north-america/us/new-york.html.
- **NYS Streets (functional class)** — https://data.gis.ny.gov/maps/7d5dff6bcf664e6f83abee9968fc7916 (arterial / collector / local classifications).

### Boundaries
- **Westchester municipalities (48 polygons)** — Westchester GeoHub.
- **Census tracts + block groups 2020** — Census TIGER/Line: https://www2.census.gov/geo/tiger/TIGER2024/.

### Demographics (block group + tract, ACS 5-year vintage)
Pull from Census API https://www.census.gov/data/developers/data-sets/acs-5year.html (free, API key required, instant).

| Table | Variable | Why |
|-------|----------|-----|
| B17001 | % below poverty | Equity |
| B25044 | % no vehicle available | Walking dependence |
| B08301 | Means to work (walked) | Active transportation share |
| B18101 | % with disability | ADA priority |
| B01001 | % age 65+ | Senior mobility |
| B03002 | % minority (non-Hispanic white denominator) | Equity |
| B16004 | % limited English | Outreach planning |
| B19013 | Median household income | Disparity stratification |

### Equity indices (overlay choropleths)
| Layer | Source | URL | Resolution |
|-------|--------|-----|------------|
| CDC Social Vulnerability Index | CDC/ATSDR | https://www.atsdr.cdc.gov/place-health/ | Tract |
| EPA EJScreen | EPA | https://www.epa.gov/ejscreen | Block group |
| CEJST (Justice40 disadvantaged) | Federal CEQ | https://screeningtool.geoplatform.gov | Tract |
| USDOT ETC Explorer | USDOT | https://experience.arcgis.com/experience/0920984aa80a4362b8778d779b090723/ | Tract, 5 components |
| HUD Low-to-Moderate Income | HUD | https://hudgis-hud.opendata.arcgis.com | Block group |

### Pedestrian safety
| Layer | Source | URL | Notes |
|-------|--------|-----|-------|
| NYS DOT pedestrian crash density | NYS DOT (ALIS) | https://www.dot.ny.gov/display/programs/pedestrian/safety-education/crash-data | Street-level requires FOIL — start with county aggregates |
| ITSMR Traffic Safety Statistical Repository | UAlbany ITSMR | https://www.itsmr.org/traffic-safety-statistical-repository/ | County + municipality tables |
| NHTSA FARS | NHTSA | ftp://ftp.nhtsa.dot.gov/fars/ + API https://crashviewer.nhtsa.dot.gov/CrashAPI | 1975–present, fatalities only |
| NYC Vision Zero View | NYC DOT | https://vzv.nyc/ | Context for Bronx border |

### Destinations (walkability)
| Layer | Source | URL |
|-------|--------|-----|
| K-12 schools (public + private) | NYSED + NYS GIS | https://data.gis.ny.gov/maps/schools-k-12 + https://www.p12.nysed.gov/irs/schoolDirectory/ |
| MTA Metro-North stations (GTFS) | MTA | https://data.ny.gov/Transportation/MTA-General-Transit-Feed-Specification-GTFS-Static/fgm6-ccue |
| Bee-Line Bus GTFS | Westchester County | Transitland feed `f-dr7-westchestercountybee~linesystem` |
| Westchester County Parks | Westchester GeoHub | GeoHub parks layer |
| Hospitals + senior centers | HHS HRSA + NYS DOH | https://data.hrsa.gov |
| Supermarkets + food deserts | USDA Food Access Research Atlas | https://www.ers.usda.gov/data-products/food-access-research-atlas/download-the-data |

---

## 7. Methodology

### Current state (v5.3, 2025-11)
- 60,626 road segments at 20m length, 35m perpendicular buffer, 35% detection threshold, 100% accuracy on 17 ground-truth segments.
- **Result: 22.8% &ge;1-side coverage (13.9% both-sides + 8.9% one-side-only).** Historical headline of "8.56%" referred only to the one-side-only slice and understated the headline planners/grant applications actually cite. Still almost certainly understates true coverage in suburban Westchester due to (a) incomplete OSM tagging and (b) uniform-buffer mismatch with arterial setbacks.

### Target methodology: hybrid 3-layer (phase 2)

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 1: Ingest authoritative sidewalk geometries (best truth)  │
│  - Westchester County GeoHub `sidewalks-1` (per-municipality)   │
│  - NYC Planimetric Sidewalk (southern border, ±1.25 ft)         │
│  - OSM `sidewalk:left/right=yes` tags                           │
│  Output: westchester_sidewalk_authoritative.parquet             │
│  Confidence flag: source=authoritative_municipal                │
└─────────────────────────────────────────────────────────────────┘
                              │
                              v
┌─────────────────────────────────────────────────────────────────┐
│  STEP 2: Gap-fill with Tile2Net deep learning                   │
│  - Pull NYS ITS 6-inch / 1-ft Westchester orthos                │
│  - HRNet+OCR semantic segmentation (Tile2Net, MIT)              │
│  - Output polygons + topological centerlines                    │
│  - Run only in municipalities lacking authoritative coverage    │
│  Output: westchester_sidewalk_tile2net.parquet                  │
│  Confidence flag: source=tile2net_DL                            │
└─────────────────────────────────────────────────────────────────┘
                              │
                              v
┌─────────────────────────────────────────────────────────────────┐
│  STEP 3: Reconcile against road network via per-class buffer    │
│  - 20m segment length (current pipeline preserved)              │
│  - Per-functional-class buffer:                                 │
│      15m for `highway=residential` (local)                      │
│      25m for `highway=tertiary` (collector)                     │
│      35m for `highway=secondary`+ (arterial)                    │
│  - 35% detection threshold (preserved from v5.3)                │
│  Output: westchester_sidewalk_v6.0.parquet                      │
│  Per-segment: coverage_left_pct, coverage_right_pct,            │
│               coverage_class, source_tier, confidence           │
└─────────────────────────────────────────────────────────────────┘
                              │
                              v
┌─────────────────────────────────────────────────────────────────┐
│  STEP 4: Coverage metrics + equity joins                        │
│  - Spatial join to block groups → demographics                  │
│  - Spatial join to CEJST / SVI / EJScreen → flags               │
│  - Compute Theil T disparity, Justice40 metrics                 │
│  Output: westchester_segments_enriched.parquet                  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              v
┌─────────────────────────────────────────────────────────────────┐
│  STEP 5: Tile generation                                        │
│  - tippecanoe -zg --drop-densest-as-needed -o sidewalks.pmtiles │
│  - Generate basemap clip from Protomaps NY-metro                │
│  Output: westchester-sidewalks.pmtiles, overlays.pmtiles        │
└─────────────────────────────────────────────────────────────────┘
```

### Coverage metrics to compute
1. **One-sided coverage**: `sum(seg_length where any sidewalk) / sum(seg_length)` — headline number.
2. **Two-sided coverage**: `sum(seg_length where left AND right) / sum(seg_length)`.
3. **Coverage ratio per segment** (DVRPC formula): `parallel_sidewalk_length / segment_length`, classified into bins (0, 0–25, 25–50, 50–75, 75–100, 100%+).
4. **Coverage by FHWA functional class** (arterial / collector / local).
5. **¼-mile and ½-mile transit gap rate**: `no-sidewalk segment-length within buffer of stops / total segment-length within buffer`.
6. **School-zone gap rate**: same logic, 0.25 and 0.5 mi around K-12.
7. **Disparity ratio**: coverage in lowest-income quintile block groups ÷ highest-income quintile.
8. **CEJST disadvantaged coverage** vs non-disadvantaged.
9. **Cul-de-sac handling**: exclude `highway=residential` segments with no through-connectivity from denominator (document choice).
10. **Network connectivity**: largest connected sidewalk component as % of total centerline length.

### Validation
- Stratified random sample, **N=400 segments** (≈1.3% of 31,605) by (functional class × municipality × predicted coverage decile). Binomial CI ±5 pp.
- Ground truth: Google Street View + Mapillary, two independent reviewers, Cohen's kappa ≥ 0.80 target.
- 50-segment field walk-through in Yonkers (urban) + Bedford (rural) for true ground truth.
- Publish per-stratum precision/recall in methodology page.

### Update cadence
| Layer | Cadence |
|-------|---------|
| OSM road network | Monthly (automated Geofabrik) |
| Authoritative municipal sidewalks | Quarterly check |
| Tile2Net inference | Annual (after NYS ortho release, typically late spring) |
| ACS 5-year | Annual (December release) |
| CEJST / EJScreen | Per-version bump |
| Pedestrian crashes | Annual |
| GTFS | Quarterly |
| User-reported corrections | Continuous queue, monthly batch review |

---

## 8. System Architecture

### Component diagram

```
┌──────────────────────────────────────────────────────────────────┐
│                    BUILD PIPELINE (offline, on-demand)           │
│                                                                  │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────────────┐ │
│  │ OSM Overpass │   │ Westchester  │   │  NYS ITS aerials     │ │
│  │   + Geofab   │   │  GeoHub REST │   │  (Tile2Net inputs)   │ │
│  └──────┬───────┘   └──────┬───────┘   └──────────┬───────────┘ │
│         │                  │                      │              │
│         v                  v                      v              │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Python ETL (scripts/etl/)                                │   │
│  │  - merge_authoritative.py                                 │   │
│  │  - run_tile2net_inference.py                              │   │
│  │  - reconcile_per_class_buffer.py (extends v5.3 pipeline)  │   │
│  │  - enrich_with_demographics.py                            │   │
│  └──────┬───────────────────────────────────────────────────┘   │
│         │                                                        │
│         v                                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  westchester_segments_enriched.parquet (canonical)        │   │
│  │  + GeoJSON exports for tippecanoe                         │   │
│  └──────┬───────────────────────────────────────────────────┘   │
│         │                                                        │
│         v                                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  tippecanoe → .pmtiles                                    │   │
│  │  pmtiles extract Protomaps → basemap.pmtiles              │   │
│  └──────┬───────────────────────────────────────────────────┘   │
│         │                                                        │
│         v                                                        │
│      git push (artifacts as gh release, not in history)         │
└──────────────────────────────────────────────────────────────────┘
                              │
                              │  (git pull on server,
                              │   docker compose up -d)
                              v
┌──────────────────────────────────────────────────────────────────┐
│                  RUNTIME (mini PC, 24/7)                         │
│                                                                  │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  cloudflared (systemd) ── Cloudflare Tunnel ── Internet    │ │
│  └────────────────────────────────────────────────────────────┘ │
│                              │                                   │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Caddy 2 :80 :443 (Docker)                                  │ │
│  │  - / → static-site:80                                       │ │
│  │  - /api/ → fastapi:8000                                     │ │
│  │  - gzip, security headers, CORS                             │ │
│  └────────────┬──────────────────────────┬────────────────────┘ │
│               │                          │                       │
│               v                          v                       │
│  ┌────────────────────────┐   ┌────────────────────────────┐    │
│  │  static-site (nginx)   │   │  fastapi (existing API)    │    │
│  │  - index.html           │   │  - /api/search             │    │
│  │  - bundle.js (MapLibre) │   │  - /api/stats              │    │
│  │  - westchester.pmtiles  │   │  - /api/edits (POST)       │    │
│  │  - basemap.pmtiles      │   │  - reads parquet via       │    │
│  │  - overlays.pmtiles     │   │    DuckDB-spatial          │    │
│  │  - stats.json           │   │                            │    │
│  │  - data downloads       │   │                            │    │
│  └────────────────────────┘   └────────────────────────────┘    │
└──────────────────────────────────────────────────────────────────┘
```

### Why no PostGIS at runtime
The dataset is ~30 MB of vector tiles + ~100 MB of parquet — DuckDB-spatial opens those read-only with millisecond latency. PostGIS is overhead for nothing here. If/when crowd-edit submissions ramp and need transactional writes, introduce Postgres as a separate `edits-db` service; the read path stays static.

---

## 9. Feature Inventory

Numbered for traceability with implementation tasks.

### Phase 1: MVP map (everything must work without backend)
1. Load and display Westchester boundary + 48 municipalities.
2. Display sidewalk coverage layer (60,626 segments) styled by 3-class coverage.
3. Zoom / pan with `+`/`−` buttons and drag.
4. Click segment → sidebar shows all attributes.
5. Layer toggles: Sidewalks ✓, Municipalities ✓, Schools (placeholder), Transit (placeholder).
6. Legend (bottom-left): swatches + counts, collapsible.
7. Free-text geosearch (Nominatim public endpoint, debounced).
8. URL hash state preservation (`#z/lat/lng/layers`).
9. Share button (copies current URL).
10. Mobile-responsive bottom drawer for sidebar.
11. Print-to-PDF via browser print stylesheet.
12. Download CTA → static GeoJSON/Parquet links.
13. Methodology page (static, no interactivity).
14. About page (project context + acknowledgements).

### Phase 2: Methodology upgrade
15. Hybrid 3-layer dataset replaces v5.3 (authoritative + Tile2Net + buffer reconciliation).
16. Per-segment `source_tier` and `confidence` exposed in popup + legend hatching for low-confidence segments.
17. Per-functional-class buffer noted in methodology page.

### Phase 3: Equity, crash, destination overlays
18. ACS demographic choropleth toggles (% poverty, % no vehicle, % senior, % disability, % minority, % LEP, median income).
19. CDC SVI choropleth + 4-theme breakdowns.
20. EJScreen choropleth.
21. CEJST Justice40 disadvantaged polygons + flag.
22. USDOT ETC Explorer composite + 5 components.
23. HUD LMI choropleth.
24. Pedestrian crash heatmap (NYS DOT + NHTSA FARS).
25. K-12 school points (NYSED).
26. Metro-North station points (GTFS).
27. Bee-Line bus stop points (GTFS).
28. Westchester County Parks polygons.
29. Hospital + senior center points.
30. Food Access Atlas low-access tracts overlay.
31. Bivariate choropleth: coverage × CEJST flag.

### Phase 4: Gap analysis + walksheds
32. Pre-computed gap-ratio classification per segment (DVRPC 3-class formula).
33. ¼-mile + ½-mile transit gap-rate dashboard.
34. ¼-mile + ½-mile school gap-rate dashboard.
35. Metro-North station walksheds (sidewalk-network vs street-network ratio).
36. Islands of connectivity (graph connected-components colorized).
37. Two-way click: destination ↔ blocking gap.
38. Stats by municipality (sparkline chart in bottom panel).
39. Disparity ratio per municipality table.

### Phase 5: Crowd edits
40. Editor registration (email magic-link via Cloudflare Access).
41. Propose-feature form (sidewalk presence correction).
42. Submission queue for admin review.
43. Monthly batch merge into canonical layer.
44. Edit history visible per segment.

### Phase 6: Extras
45. Per-segment Street View embed (Google Maps Embed API).
46. Print map → PDF with title, legend, scale bar, North arrow.
47. CSV/Excel export of currently-filtered segments.
48. "Tour" / guided narrative overlay for first-time visitors.
49. RSS feed of methodology / data updates.
50. Public-facing changelog page.

---

## 10. File Structure

New files only listed; existing files marked "(extend)".

```
Westchester2_Final/
├── Westchester/
│   ├── Technical/
│   │   ├── docs/
│   │   │   ├── 2026-05-28-sidewalk-public-webmap-plan.md   # THIS DOC
│   │   │   ├── METHODOLOGY_v6.md                           # NEW (Phase 2)
│   │   │   └── VALIDATION_REPORT_v6.md                     # NEW (Phase 2)
│   │   ├── src/
│   │   │   ├── api/
│   │   │   │   └── main.py                                 # (extend) add /api/edits, /api/walksheds
│   │   │   ├── etl/                                        # NEW directory
│   │   │   │   ├── merge_authoritative.py                  # Phase 2
│   │   │   │   ├── run_tile2net_inference.py               # Phase 2
│   │   │   │   ├── reconcile_per_class_buffer.py           # Phase 2 (extends v5.3)
│   │   │   │   ├── enrich_with_demographics.py             # Phase 3
│   │   │   │   ├── compute_walksheds.py                    # Phase 4 (Pandana)
│   │   │   │   └── build_tiles.py                          # Phase 0 (tippecanoe wrapper)
│   │   │   └── webmap/                                     # NEW directory (replaces dashboard frontend)
│   │   │       ├── index.html                              # Phase 1
│   │   │       ├── src/
│   │   │       │   ├── main.ts                             # Phase 1
│   │   │       │   ├── map.ts                              # Phase 1
│   │   │       │   ├── layers/
│   │   │       │   │   ├── sidewalks.ts                    # Phase 1
│   │   │       │   │   ├── municipalities.ts               # Phase 1
│   │   │       │   │   ├── schools.ts                      # Phase 3
│   │   │       │   │   ├── transit.ts                      # Phase 3
│   │   │       │   │   ├── crashes.ts                      # Phase 3
│   │   │       │   │   ├── demographics.ts                 # Phase 3
│   │   │       │   │   └── walksheds.ts                    # Phase 4
│   │   │       │   ├── ui/
│   │   │       │   │   ├── sidebar.ts                      # Phase 1
│   │   │       │   │   ├── legend.ts                       # Phase 1
│   │   │       │   │   ├── search.ts                       # Phase 1
│   │   │       │   │   ├── filters.ts                      # Phase 1
│   │   │       │   │   ├── share.ts                        # Phase 1
│   │   │       │   │   └── popup.ts                        # Phase 1
│   │   │       │   ├── state/
│   │   │       │   │   ├── store.ts                        # Phase 1 (URL hash sync)
│   │   │       │   │   └── types.ts                        # Phase 1
│   │   │       │   ├── styles/
│   │   │       │   │   ├── main.css                        # Phase 1
│   │   │       │   │   └── basemap-light.json              # Phase 1 (MapLibre style spec)
│   │   │       │   └── pages/
│   │   │       │       ├── about.html                      # Phase 1
│   │   │       │       └── methodology.html                # Phase 2
│   │   │       ├── public/
│   │   │       │   └── data/
│   │   │       │       ├── westchester-sidewalks.pmtiles   # built artifact
│   │   │       │       ├── westchester-overlays.pmtiles    # built artifact
│   │   │       │       ├── ny-metro-basemap.pmtiles        # built artifact
│   │   │       │       ├── municipalities.geojson          # small, raw
│   │   │       │       ├── stats.json                      # dashboard summary
│   │   │       │       └── downloads/
│   │   │       │           ├── sidewalks-v6.geojson.gz
│   │   │       │           ├── sidewalks-v6.fgb
│   │   │       │           └── sidewalks-v6.parquet
│   │   │       ├── package.json
│   │   │       ├── vite.config.ts
│   │   │       └── tsconfig.json
│   │   └── tests/
│   │       ├── etl/
│   │       │   ├── test_merge_authoritative.py             # Phase 2
│   │       │   ├── test_reconcile_per_class_buffer.py      # Phase 2
│   │       │   ├── test_enrich_with_demographics.py        # Phase 3
│   │       │   └── test_build_tiles.py                     # Phase 0
│   │       └── webmap/
│   │           ├── map.spec.ts                             # Phase 1 (Playwright)
│   │           ├── filters.spec.ts                         # Phase 1
│   │           └── popup.spec.ts                           # Phase 1
│   └── Outputs/
│       └── webmap-deploy/
│           ├── docker-compose.yml                          # Phase 6
│           ├── Caddyfile                                   # Phase 6
│           ├── cloudflared.yml                             # Phase 6
│           └── README.md                                   # Phase 6 deployment runbook
└── docs/
    └── superpowers/
        └── plans/                                          # (writing-plans default; not used here)
```

---

## 11. Implementation Phases

Each task is bite-sized (2–5 min). Steps include exact code, commands, and expected output. TDD where applicable.

### Phase 0: Bootstrap & Tile Build

Goal: produce `westchester-sidewalks.pmtiles` from the existing v5.3 GeoJSON, served by a local nginx, viewable on `http://localhost`.

#### Task 0.1: Install tippecanoe and pmtiles CLI

**Files:** none (tooling)

- [ ] **Step 1:** On the dev machine, install via Homebrew (Mac) or build from source on Windows via WSL2.

```bash
# WSL2 / Linux
sudo apt update && sudo apt install -y build-essential libsqlite3-dev zlib1g-dev
git clone https://github.com/felt/tippecanoe.git
cd tippecanoe && make -j && sudo make install
# Verify
tippecanoe --version
# Expected: tippecanoe v2.x.x (felt fork)

# pmtiles CLI
go install github.com/protomaps/go-pmtiles@latest
# OR download binary release from https://github.com/protomaps/go-pmtiles/releases
pmtiles --version
```

- [ ] **Step 2:** Commit nothing yet (system tooling).

#### Task 0.2: Build first sidewalks.pmtiles from v5.3 GeoJSON

**Files:**
- Create: `Westchester/Technical/src/etl/build_tiles.py`
- Test: `Westchester/Technical/tests/etl/test_build_tiles.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/etl/test_build_tiles.py
from pathlib import Path
from subprocess import run
import json

def test_build_sidewalks_pmtiles(tmp_path):
    """Building tiles from v5.3 GeoJSON produces a valid PMTiles file."""
    src = Path("../../TAYLOR_DELIVERABLES_v5.3/westchester_sidewalk_v5.3.geojson").resolve()
    out = tmp_path / "sidewalks.pmtiles"
    from src.etl.build_tiles import build_sidewalk_tiles
    build_sidewalk_tiles(src, out, min_zoom=9, max_zoom=15)
    assert out.exists()
    assert out.stat().st_size > 1_000_000  # >1 MB
    # Inspect header
    meta = run(["pmtiles", "show", str(out)], capture_output=True, text=True)
    assert "westchester" in meta.stdout.lower() or "sidewalk" in meta.stdout.lower()
```

- [ ] **Step 2: Run to verify failure**

```bash
cd Westchester/Technical
pytest tests/etl/test_build_tiles.py -v
# Expected: FAIL — module src.etl.build_tiles does not exist
```

- [ ] **Step 3: Implement `build_tiles.py`**

```python
# src/etl/build_tiles.py
"""Build PMTiles from sidewalk GeoJSON using tippecanoe."""
from pathlib import Path
from subprocess import run, CalledProcessError

def build_sidewalk_tiles(
    src: Path,
    out: Path,
    min_zoom: int = 9,
    max_zoom: int = 15,
    layer_name: str = "sidewalks",
) -> None:
    cmd = [
        "tippecanoe",
        f"--minimum-zoom={min_zoom}",
        f"--maximum-zoom={max_zoom}",
        "--projection=EPSG:4326",
        "--drop-densest-as-needed",
        "--extend-zooms-if-still-dropping",
        f"--layer={layer_name}",
        "--force",
        "-o", str(out),
        str(src),
    ]
    run(cmd, check=True)

if __name__ == "__main__":
    import sys
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    build_sidewalk_tiles(src, out)
    print(f"Wrote {out} ({out.stat().st_size / 1_000_000:.1f} MB)")
```

- [ ] **Step 4: Run test to verify passing**

```bash
pytest tests/etl/test_build_tiles.py -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add Westchester/Technical/src/etl/build_tiles.py Westchester/Technical/tests/etl/test_build_tiles.py
git commit -m "feat(etl): build PMTiles from v5.3 sidewalk GeoJSON via tippecanoe"
```

#### Task 0.3: Build NY-metro basemap clip

**Files:** Create: `Westchester/Technical/src/etl/build_basemap.sh`

- [ ] **Step 1:** Identify a recent Protomaps daily build URL.

```bash
# Browse https://maps.protomaps.com/builds and copy a recent .pmtiles URL,
# e.g. https://build.protomaps.com/20260501.pmtiles
```

- [ ] **Step 2: Write the script**

```bash
#!/usr/bin/env bash
# src/etl/build_basemap.sh
set -euo pipefail
DAILY="${1:-https://build.protomaps.com/20260501.pmtiles}"
OUT="${2:-Westchester/Technical/src/webmap/public/data/ny-metro-basemap.pmtiles}"
# Bounding box: NYC + lower Hudson Valley
BBOX="-74.6,40.7,-73.4,41.6"
pmtiles extract "$DAILY" "$OUT" --bbox="$BBOX" --maxzoom=15
echo "Wrote $OUT ($(du -h "$OUT" | cut -f1))"
```

- [ ] **Step 3:** Make executable and run.

```bash
chmod +x Westchester/Technical/src/etl/build_basemap.sh
bash Westchester/Technical/src/etl/build_basemap.sh
# Expected: writes ~1-4 GB file
```

- [ ] **Step 4: Commit**

```bash
git add Westchester/Technical/src/etl/build_basemap.sh
git commit -m "feat(etl): extract NY-metro basemap clip from Protomaps daily build"
```

#### Task 0.4: Local smoke test — serve PMTiles via Python

- [ ] **Step 1:** Serve and verify Range support.

```bash
cd Westchester/Technical/src/webmap/public/data
python3 -m http.server 8000
# In another terminal:
curl -I http://localhost:8000/westchester-sidewalks.pmtiles
# Expected: 200 OK, Accept-Ranges: bytes
curl -H "Range: bytes=0-1023" -I http://localhost:8000/westchester-sidewalks.pmtiles
# Expected: 206 Partial Content
```

- [ ] **Step 2:** Confirm a `pmtiles` CLI tile-extract round-trip works.

```bash
pmtiles tile http://localhost:8000/westchester-sidewalks.pmtiles 12 1234 1567 > /tmp/tile.pbf
# Expected: writes a non-empty .pbf
file /tmp/tile.pbf
# Expected: data (non-empty)
```

---

### Phase 1: Static MapLibre Frontend

Goal: a self-contained MapLibre app at `Westchester/Technical/src/webmap/` that loads the basemap + sidewalks PMTiles and supports features 1–14.

#### Task 1.1: Vite + MapLibre scaffold

**Files:**
- Create: `Westchester/Technical/src/webmap/package.json`
- Create: `Westchester/Technical/src/webmap/vite.config.ts`
- Create: `Westchester/Technical/src/webmap/tsconfig.json`
- Create: `Westchester/Technical/src/webmap/index.html`

- [ ] **Step 1: Scaffold**

```bash
cd Westchester/Technical/src
npm create vite@latest webmap -- --template vanilla-ts
cd webmap
npm install maplibre-gl pmtiles
npm install -D @types/node
```

- [ ] **Step 2: `index.html`**

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Westchester Sidewalk Coverage</title>
  <link rel="stylesheet" href="/src/styles/main.css" />
</head>
<body>
  <header id="topbar">
    <h1>Westchester Sidewalk Coverage</h1>
    <nav><a href="/about.html">About</a> <a href="/methodology.html">Methodology</a> <a href="/data/downloads/">Data</a></nav>
  </header>
  <main id="app">
    <aside id="sidebar"></aside>
    <div id="map"></div>
    <div id="legend"></div>
  </main>
  <script type="module" src="/src/main.ts"></script>
</body>
</html>
```

- [ ] **Step 3: Commit**

```bash
git add Westchester/Technical/src/webmap/package.json Westchester/Technical/src/webmap/vite.config.ts Westchester/Technical/src/webmap/tsconfig.json Westchester/Technical/src/webmap/index.html Westchester/Technical/src/webmap/src/
git commit -m "feat(webmap): vite + MapLibre + PMTiles scaffold"
```

#### Task 1.2: MapLibre map initialization with PMTiles protocol

**Files:** Create: `Westchester/Technical/src/webmap/src/main.ts`, `src/map.ts`

- [ ] **Step 1: Write the test (Playwright e2e)**

```ts
// tests/webmap/map.spec.ts
import { test, expect } from '@playwright/test';

test('map loads and shows Westchester', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  const canvas = page.locator('#map canvas.maplibregl-canvas');
  await expect(canvas).toBeVisible({ timeout: 5000 });
  // Initial viewport should be Westchester
  const url = page.url();
  expect(url).toMatch(/#\d{1,2}\/41\.\d+\/-73\.\d+/);
});
```

- [ ] **Step 2: Implement `map.ts`**

```ts
// src/map.ts
import maplibregl from 'maplibre-gl';
import { Protocol } from 'pmtiles';
import 'maplibre-gl/dist/maplibre-gl.css';

export function initMap(container: string): maplibregl.Map {
  const protocol = new Protocol();
  maplibregl.addProtocol('pmtiles', protocol.tile);

  const map = new maplibregl.Map({
    container,
    style: '/src/styles/basemap-light.json',
    center: [-73.78, 41.05], // Westchester centroid
    zoom: 10,
    hash: true,             // sync URL hash with viewport
    maxBounds: [[-74.1, 40.85], [-73.3, 41.45]],
  });

  map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), 'top-left');
  map.addControl(new maplibregl.ScaleControl({ unit: 'imperial' }), 'bottom-right');
  map.addControl(new maplibregl.AttributionControl({ compact: false }), 'bottom-right');

  return map;
}
```

- [ ] **Step 3: `main.ts`**

```ts
// src/main.ts
import { initMap } from './map';
import { addSidewalkLayer } from './layers/sidewalks';
import { addMunicipalityLayer } from './layers/municipalities';
import { initSidebar } from './ui/sidebar';
import { initLegend } from './ui/legend';
import { initSearch } from './ui/search';

const map = initMap('map');
map.on('load', () => {
  addMunicipalityLayer(map);
  addSidewalkLayer(map);
  initSidebar(map);
  initLegend();
  initSearch(map);
});
```

- [ ] **Step 4: Run dev server, manually verify map loads**

```bash
npm run dev
# Open http://localhost:5173 — should see Westchester basemap
```

- [ ] **Step 5: Commit**

```bash
git add src/main.ts src/map.ts
git commit -m "feat(webmap): MapLibre init with PMTiles protocol and Westchester viewport"
```

#### Task 1.3: Sidewalk layer with 3-class diverging style

**Files:** Create: `Westchester/Technical/src/webmap/src/layers/sidewalks.ts`

- [ ] **Step 1: Implement**

```ts
// src/layers/sidewalks.ts
import maplibregl from 'maplibre-gl';

const COLOR_NO = '#D55E00';
const COLOR_ONE = '#E69F00';
const COLOR_BOTH = '#009E73';
const COLOR_UNKNOWN = '#CCCCCC';

export function addSidewalkLayer(map: maplibregl.Map): void {
  map.addSource('sidewalks', {
    type: 'vector',
    url: 'pmtiles:///data/westchester-sidewalks.pmtiles',
    attribution: 'Sidewalk analysis © Westchester Sidewalks project · OSM road network © OpenStreetMap contributors',
  });

  map.addLayer({
    id: 'sidewalks-line',
    type: 'line',
    source: 'sidewalks',
    'source-layer': 'sidewalks',
    paint: {
      'line-color': [
        'match',
        ['get', 'coverage_type'],
        'none',  COLOR_NO,
        'one',   COLOR_ONE,
        'both',  COLOR_BOTH,
        COLOR_UNKNOWN,
      ],
      'line-width': [
        'interpolate', ['linear'], ['zoom'],
        9, 0.5,
        12, 1.5,
        16, 3.0,
      ],
      'line-opacity': 0.9,
    },
  }, 'road-label'); // insert beneath road labels (DVRPC convention)
}
```

- [ ] **Step 2:** Manually verify all three colors appear by panning around Yonkers (dense) vs Bedford (sparse).

- [ ] **Step 3: Commit**

```bash
git add src/layers/sidewalks.ts
git commit -m "feat(webmap): sidewalk layer with Wong colorblind-safe 3-class palette"
```

#### Task 1.4: Click-to-inspect sidebar popup

**Files:** Create: `Westchester/Technical/src/webmap/src/ui/popup.ts`, `src/ui/sidebar.ts`

- [ ] **Step 1: Test**

```ts
// tests/webmap/popup.spec.ts
import { test, expect } from '@playwright/test';

test('clicking a sidewalk segment opens sidebar with attributes', async ({ page }) => {
  await page.goto('http://localhost:5173/#13/41.05/-73.78');
  await page.waitForTimeout(2000); // tiles load
  // Click near a known sidewalk segment in central Westchester
  await page.locator('#map').click({ position: { x: 500, y: 300 } });
  await expect(page.locator('#sidebar .popup-attributes')).toBeVisible();
  await expect(page.locator('#sidebar')).toContainText(/coverage_type|left_pct|right_pct/i);
});
```

- [ ] **Step 2: Implement `sidebar.ts`**

```ts
// src/ui/sidebar.ts
import maplibregl from 'maplibre-gl';
import { renderPopup } from './popup';

export function initSidebar(map: maplibregl.Map): void {
  const sidebar = document.getElementById('sidebar')!;
  map.on('click', 'sidewalks-line', (e) => {
    const f = e.features?.[0];
    if (!f) return;
    sidebar.innerHTML = renderPopup(f.properties || {});
    sidebar.classList.add('open');
  });
  map.on('mouseenter', 'sidewalks-line', () => map.getCanvas().style.cursor = 'pointer');
  map.on('mouseleave', 'sidewalks-line', () => map.getCanvas().style.cursor = '');
}
```

- [ ] **Step 3: Implement `popup.ts`**

```ts
// src/ui/popup.ts
export function renderPopup(props: Record<string, any>): string {
  const pct = (n: any) => (n == null ? '—' : `${Math.round(n)}%`);
  return `
    <div class="popup-attributes">
      <h3>Segment ${props.road_id ?? ''}</h3>
      <dl>
        <dt>Coverage</dt><dd>${props.coverage_type ?? 'unknown'}</dd>
        <dt>Left side</dt><dd>${pct(props.left_pct)}</dd>
        <dt>Right side</dt><dd>${pct(props.right_pct)}</dd>
        <dt>Segment length</dt><dd>${(props.road_length_ft ?? 0).toFixed(0)} ft</dd>
        <dt>Source</dt><dd>${props.source_tier ?? 'buffer_inferred'}</dd>
      </dl>
      <button onclick="document.getElementById('sidebar').classList.remove('open')">Close</button>
    </div>
  `;
}
```

- [ ] **Step 4: Run tests**

```bash
npx playwright test tests/webmap/popup.spec.ts
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/ui/sidebar.ts src/ui/popup.ts tests/webmap/popup.spec.ts
git commit -m "feat(webmap): sidebar popup on segment click with attributes"
```

#### Task 1.5: Legend, layer toggles, filters

Subtasks (each one commit):
- [ ] 1.5a — Legend component with hatched pattern for "no sidewalk" and colored swatches; ARIA labels.
- [ ] 1.5b — Layer toggle UI with checkboxes wired to `map.setLayoutProperty(id, 'visibility', 'visible' | 'none')`.
- [ ] 1.5c — Municipality dropdown filter using `map.setFilter('sidewalks-line', ['==', ['get', 'municipality'], <name>])`.
- [ ] 1.5d — Coverage class dropdown filter.
- [ ] 1.5e — Combined filter state in `state/store.ts` with URL hash sync (extend MapLibre's `hash: true` with custom layer params).

Each subtask: write test → implement → commit. ~10–15 min each.

#### Task 1.6: Search (Nominatim public)

**Files:** Create: `Westchester/Technical/src/webmap/src/ui/search.ts`

- [ ] **Step 1: Implement** (debounced 300ms, restrict to Westchester bounding box)

```ts
// src/ui/search.ts
import maplibregl from 'maplibre-gl';

export function initSearch(map: maplibregl.Map): void {
  const input = document.createElement('input');
  input.type = 'search';
  input.placeholder = 'Search address or street…';
  input.className = 'map-search';
  document.getElementById('map')!.appendChild(input);

  let t: number | undefined;
  input.addEventListener('input', () => {
    window.clearTimeout(t);
    t = window.setTimeout(async () => {
      const q = encodeURIComponent(input.value);
      if (!q) return;
      const url = `https://nominatim.openstreetmap.org/search?format=json&q=${q}&viewbox=-74.1,41.45,-73.3,40.85&bounded=1&limit=5`;
      const res = await fetch(url, { headers: { 'Accept-Language': 'en-US' } });
      const hits = await res.json();
      if (hits[0]) {
        map.flyTo({ center: [parseFloat(hits[0].lon), parseFloat(hits[0].lat)], zoom: 16 });
      }
    }, 300);
  });
}
```

- [ ] **Step 2:** Manually test.

- [ ] **Step 3: Commit**

```bash
git add src/ui/search.ts
git commit -m "feat(webmap): debounced geosearch via Nominatim, bounded to Westchester"
```

#### Task 1.7–1.14: Remaining phase 1 features

Each as a separate task with test + implementation + commit. Compressed for plan readability:

- [ ] **1.7** Share-via-link button copies `location.href` to clipboard.
- [ ] **1.8** Mobile bottom-drawer for sidebar (CSS `@media (max-width: 768px)`, transform-based slide).
- [ ] **1.9** Print stylesheet (`@media print { #sidebar { display: none } #legend { position: absolute; bottom: 8px; left: 8px; background: white } }`).
- [ ] **1.10** Static `methodology.html` + `about.html` pages linked from topbar.
- [ ] **1.11** Stats panel (bottom collapsible) reads `stats.json` and shows total roads / miles / coverage breakdown.
- [ ] **1.12** Data download links to `/data/downloads/sidewalks-v5.3.geojson.gz` and Parquet equivalent.
- [ ] **1.13** Accessibility audit: run axe-core via Playwright, fix any violations.
- [ ] **1.14** Lighthouse target: Performance ≥ 90, Accessibility ≥ 95, Best Practices ≥ 90. Iterate until met.

---

### Phase 2: Methodology Upgrade (Hybrid 3-Layer)

Goal: replace v5.3 with hybrid 3-layer dataset (`westchester_sidewalk_v6.parquet`) and rebuild tiles.

#### Task 2.1: Ingest Westchester GeoHub authoritative sidewalks

**Files:** Create: `Westchester/Technical/src/etl/merge_authoritative.py`, `tests/etl/test_merge_authoritative.py`

- [ ] **Step 1: Test**

```python
def test_pull_geohub_sidewalks_returns_gdf():
    from src.etl.merge_authoritative import pull_geohub_sidewalks
    gdf = pull_geohub_sidewalks(layer_id=0, bbox=(-73.85, 40.95, -73.75, 41.05))
    assert len(gdf) > 0
    assert gdf.crs.to_epsg() == 4326
```

- [ ] **Step 2: Implement**

```python
# src/etl/merge_authoritative.py
"""Pull authoritative sidewalks from Westchester County GeoHub."""
import geopandas as gpd
import requests
from io import BytesIO

WC_REST = "https://giswww.westchestergov.com/ArcGIS/rest/services/CADWMS/MapServer"

def pull_geohub_sidewalks(layer_id: int, bbox: tuple[float, float, float, float]) -> gpd.GeoDataFrame:
    """Pull GeoJSON for a sidewalk layer from Westchester REST endpoint."""
    minx, miny, maxx, maxy = bbox
    url = f"{WC_REST}/{layer_id}/query"
    params = {
        "where": "1=1",
        "geometry": f"{minx},{miny},{maxx},{maxy}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "*",
        "outSR": "4326",
        "f": "geojson",
        "resultRecordCount": 2000,
    }
    r = requests.get(url, params=params, timeout=60)
    r.raise_for_status()
    return gpd.read_file(BytesIO(r.content))
```

- [ ] **Step 3:** Verify test passes against the live endpoint (or mocked).

- [ ] **Step 4: Commit.**

#### Task 2.2–2.6: Remaining phase 2 work

- [ ] **2.2** Pull NYC Planimetric Sidewalk via Socrata API for southern border, store as parquet.
- [ ] **2.3** OSM Overpass query for `sidewalk:*` tags within Westchester admin polygon, normalize to common schema.
- [ ] **2.4** Tile2Net inference setup: install (`pip install tile2net`), download NYS Westchester orthos (NYS gives a tile-index shapefile + S3 URLs), run inference on municipalities lacking authoritative coverage. Output: polygons + centerlines parquet.
- [ ] **2.5** Reconciliation: extend `sidewalk_analysis_v5_3.py` into `reconcile_per_class_buffer.py` — per-functional-class buffer (15/25/35m), source_tier flag, confidence score.
- [ ] **2.6** Rebuild tiles from v6 GeoJSON; update `METHODOLOGY_v6.md`; validation script regenerates 100% accuracy report on 17 ground-truth segments + N=400 stratified sample.

---

### Phase 3: Equity, Crash, Destination Overlays

Goal: feature inventory items 18–31. Each layer is one task: pull data → normalize → join → add MapLibre layer → toggle.

Repeat pattern for each of these layers (each ~30–60 min):

- [ ] **3.1** ACS B17001 % poverty by block group → choropleth source layer.
- [ ] **3.2** ACS B25044 % no vehicle.
- [ ] **3.3** ACS B18101 % disability.
- [ ] **3.4** ACS B01001 % senior (65+).
- [ ] **3.5** ACS B03002 % minority.
- [ ] **3.6** ACS B16004 % LEP.
- [ ] **3.7** ACS B19013 median income.
- [ ] **3.8** CDC SVI tract layer (overall + 4 themes).
- [ ] **3.9** EJScreen block-group layer.
- [ ] **3.10** CEJST disadvantaged tract polygons + flag.
- [ ] **3.11** USDOT ETC Explorer composite + 5 components.
- [ ] **3.12** HUD LMI block-group layer.
- [ ] **3.13** NYS DOT pedestrian crash heatmap (FOIL for street-level; start with aggregate).
- [ ] **3.14** NHTSA FARS fatalities point layer.
- [ ] **3.15** NYSED K-12 schools point layer.
- [ ] **3.16** MTA Metro-North station point layer + GTFS metadata in popup.
- [ ] **3.17** Bee-Line bus stop point layer.
- [ ] **3.18** Westchester County Parks polygon layer.
- [ ] **3.19** HRSA hospitals + senior centers point layer.
- [ ] **3.20** USDA Food Access Atlas low-access tracts.
- [ ] **3.21** Bivariate choropleth coverage × CEJST: 3×3 palette, dedicated legend.

For each: write a Python ETL (download → normalize → write parquet), regenerate `westchester-overlays.pmtiles`, add a `layers/<name>.ts` module, add legend entry, commit.

---

### Phase 4: Gap Analysis + Walksheds (Pandana)

Goal: feature inventory items 32–39, mirroring DVRPC's `network-routing` package.

- [ ] **4.1** Install `pandana`, `geopandas`, `networkx` in the ETL env.
- [ ] **4.2** Build the sidewalk graph: load v6 segments, snap endpoints to a node grid, write `nodes.parquet` + `edges.parquet`.
- [ ] **4.3** Build the street (vehicular) graph similarly.
- [ ] **4.4** Implement `compute_walksheds.py`:
    - Per Metro-North station, compute 1-mi walkshed on sidewalk graph + 1-mi walkshed on street graph, output polygons + `sidewalk_score = sidewalk_area / street_area`.
    - Per K-12 school, compute ¼-mile + ½-mile walksheds.
    - Per transit stop (Bee-Line), same.
- [ ] **4.5** Implement gap-rate aggregation: for each transit / school point, sum segment lengths within buffer split by coverage class; output `gap_rates.json`.
- [ ] **4.6** Implement islands of connectivity: NetworkX `connected_components` on sidewalk graph; output GeoJSON with `island_id` per segment, total miles per island.
- [ ] **4.7** Pre-classify gap ratio per segment using DVRPC formula; expose in tile attribute.
- [ ] **4.8** Two-way click UI: clicking a destination highlights nearby gaps; clicking a gap shows affected destinations.
- [ ] **4.9** Stats-by-municipality panel: sparkline of % coverage by municipality, sortable.
- [ ] **4.10** Theil T disparity decomposition (between-municipality vs within), publish in methodology page.

---

### Phase 5: Crowd Edit Submissions

Goal: feature inventory items 40–44.

- [ ] **5.1** Cloudflare Access email magic-link policy on `/edit/*` paths (free up to 50 users).
- [ ] **5.2** `/api/edits` FastAPI POST endpoint accepting `{ road_id, side, action: 'add'|'remove'|'correct', evidence: { source: 'streetview'|'photo'|'field', url?, notes? } }`.
- [ ] **5.3** Submission queue stored in `edits.duckdb` (separate file, write-only from API).
- [ ] **5.4** Admin review page (also Cloudflare Access-gated) showing pending edits map + accept/reject buttons.
- [ ] **5.5** Monthly batch merge: cron job runs `python scripts/merge_approved_edits.py`, regenerates v6.x tiles, commits artifact, deploys.
- [ ] **5.6** Public segment popup shows "X corrections submitted by community" badge + last_updated.

---

### Phase 6: Mini PC Deployment

Goal: move from dev laptop to Beelink SER8 in production.

#### Task 6.1: Procure hardware

- [ ] **6.1a** Order Beelink SER8 (Ryzen 7 8845HS, 32 GB DDR5, 1 TB NVMe).
- [ ] **6.1b** Order UPS (CyberPower CP1500AVRLCD).
- [ ] **6.1c** Order USB-C 1 TB SSD for backups.
- [ ] **6.1d** Buy domain (`westchester-sidewalks.org` or similar), point nameservers to Cloudflare.

#### Task 6.2: OS install

- [ ] **6.2a** Boot Debian 12 netinst USB; install with: SSH server only, no desktop, encrypted LVM root.
- [ ] **6.2b** Create non-root user; `sudo apt install ufw fail2ban unattended-upgrades curl git`.
- [ ] **6.2c** Enable `unattended-upgrades`; configure weekly reboot via systemd timer.
- [ ] **6.2d** Install Docker per https://docs.docker.com/engine/install/debian/.
- [ ] **6.2e** Install Tailscale: `curl -fsSL https://tailscale.com/install.sh | sh`; `tailscale up`.
- [ ] **6.2f** UFW: `ufw default deny incoming`; `ufw allow in on tailscale0`; `ufw enable`.

#### Task 6.3: Docker Compose stack

**Files:** Create: `Westchester/Outputs/webmap-deploy/docker-compose.yml`, `Caddyfile`

- [ ] **6.3a** Write `docker-compose.yml`:

```yaml
# Westchester/Outputs/webmap-deploy/docker-compose.yml
services:
  caddy:
    image: caddy:2-alpine
    restart: unless-stopped
    ports: ["127.0.0.1:8080:80"]   # cloudflared connects here
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
    depends_on: [static-site, fastapi]

  static-site:
    image: nginx:alpine
    restart: unless-stopped
    volumes:
      - ../../Westchester/Technical/src/webmap/dist:/usr/share/nginx/html:ro
      - ../../Westchester/Technical/src/webmap/public/data:/usr/share/nginx/html/data:ro

  fastapi:
    build:
      context: ../../Westchester/Technical
      dockerfile: src/api/Dockerfile
    restart: unless-stopped
    environment:
      - DATA_DIR=/data
    volumes:
      - ../../Westchester/Technical/data/processed:/data:ro

volumes:
  caddy_data:
```

- [ ] **6.3b** Write `Caddyfile`:

```caddy
# Caddyfile
{
  admin off
  servers {
    metrics
  }
}

:80 {
  encode gzip zstd

  header {
    Strict-Transport-Security "max-age=31536000; includeSubDomains"
    X-Content-Type-Options nosniff
    X-Frame-Options DENY
    Referrer-Policy strict-origin-when-cross-origin
    Permissions-Policy "geolocation=(self), microphone=(), camera=()"
  }

  @api path /api/*
  reverse_proxy @api fastapi:8000

  handle {
    root * /usr/share/nginx/html
    file_server
    @pmtiles path *.pmtiles
    header @pmtiles Cache-Control "public, max-age=86400"
  }
}
```

- [ ] **6.3c** `docker compose up -d --build` and verify via Tailscale SSH that `curl http://localhost:8080` returns HTML.

#### Task 6.4: cloudflared

- [ ] **6.4a** Install: `curl -L --output cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb && sudo dpkg -i cloudflared.deb`.
- [ ] **6.4b** Authenticate: `cloudflared tunnel login` (browser flow on a workstation reachable via Tailscale).
- [ ] **6.4c** `cloudflared tunnel create westchester-sidewalks` → records UUID.
- [ ] **6.4d** Config `/etc/cloudflared/config.yml`:

```yaml
tunnel: <UUID>
credentials-file: /etc/cloudflared/<UUID>.json
ingress:
  - hostname: sidewalks.westchester-sidewalks.org
    service: http://localhost:8080
  - service: http_status:404
```

- [ ] **6.4e** DNS: `cloudflared tunnel route dns westchester-sidewalks sidewalks.westchester-sidewalks.org`.
- [ ] **6.4f** Install as service: `sudo cloudflared service install`.
- [ ] **6.4g** Verify external access via mobile data: `curl -I https://sidewalks.westchester-sidewalks.org` → 200.

#### Task 6.5: Backups

- [ ] **6.5a** Set up nightly rsync to USB SSD via systemd timer.
- [ ] **6.5b** Install rclone + B2 credentials; weekly snapshot to Backblaze B2.

#### Task 6.6: Cloudflare hardening

- [ ] **6.6a** Enable Cloudflare WAF Managed Rules (Free tier).
- [ ] **6.6b** Rate limit rule: `/api/* → 10 req / 10s / IP`.
- [ ] **6.6c** Bot Fight Mode on.
- [ ] **6.6d** Page Rules: Cache Everything for `/data/*.pmtiles`, Edge TTL 1 day.

---

### Phase 7: Public Launch

- [ ] **7.1** Soft launch to small list (≤20 people). Collect 2 weeks of feedback.
- [ ] **7.2** Send to local press (LoHud, Patch, Westchester Magazine) with one-paragraph pitch + 3 screenshots.
- [ ] **7.3** Post to r/Westchester, r/dataisbeautiful, NYMTC mailing list, Westchester County Planning.
- [ ] **7.4** Cold-pitch a Westchester County Planning contact (planning@westchestercountyny.gov) — offer the data + map as a free resource for the next pedestrian master plan or SS4A application.
- [ ] **7.5** Set up Plausible Analytics (self-hosted, also runs on the mini PC; privacy-respecting; no cookies).
- [ ] **7.6** Monitor first 30 days; iterate on the most-used filters and most-asked questions.

---

## 12. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|-----------|
| Home internet outage | Medium | High | Mirror static site to Cloudflare Pages as cold standby; CNAME flip in 1 min |
| ISP TOS prohibits servers (Verizon/Optimum residential) | Medium-high | Medium | Cloudflare Tunnel hides this — ISP sees only outbound TLS |
| Mini PC SSD failure | Low | High | Nightly rsync to USB SSD + weekly B2; rebuild ~1 hr from clean OS |
| Power outage | Medium | Low | UPS 15-min graceful shutdown; Docker `restart: unless-stopped` |
| Cloudflare account suspension | Very low for civic content | High | Caddyfile + cloudflared config in git; re-point DNS to Pages/Fly in 10 min |
| Traffic spike (news mention) | Low-medium | Low | CF edge caches PMTiles ranges; origin sees a fraction. Static site handles 1000+ concurrent. |
| Data staleness | High | Medium | Documented annual cadence; "last updated" timestamp prominently on every layer |
| OSM road network shifts (segment IDs change) | Medium | Medium | ETL re-builds tiles from current OSM; preserve `road_id` mapping via spatial join |
| Tile2Net license + GPU requirement | Medium | Low | MIT license OK; rent A100 hour on Lambda Labs (~$1.20/hr) for annual inference run; ~$5/yr |
| NYS DOT FOIL request denied for street-level crashes | Medium | Medium | Fall back to county aggregates + NHTSA FARS; document limitation in methodology |
| Westchester County GeoHub layer schema changes | Medium | Medium | ETL test asserts known column names; fail loudly + alert via cron email |
| Accusation of "telling municipalities they don't have sidewalks" | Medium | High | Methodology page prominently lists confidence flags + acknowledges data limitations; "Report an error" CTA on every popup |
| Crowdsourced edit spam | Medium | Medium | Cloudflare Access email magic-link required; manual review queue; rate-limit submissions |
| MapLibre 5.x breaking changes | Low | Low | Pin `maplibre-gl@^4.7.0`; major versions are infrequent, well-documented migrations |
| 31K segments slow on phones | Low (vector tiles solve this) | Low | Verified during phase 1; if needed, drop densest-as-needed already in tippecanoe config |

---

## 13. Cost Summary

### One-time
| Item | Cost |
|------|------|
| Beelink SER8 (32 GB / 1 TB) | $570 |
| CyberPower CP1500AVRLCD UPS | $180 |
| USB-C 1 TB SSD (backups) | $70 |
| Domain (.org first year) | $12 |
| Cat6 patch cable | $10 |
| **One-time total** | **~$842** |

### Recurring
| Item | Annual |
|------|--------|
| Electricity (12 W avg × $0.25/kWh) | $26 |
| Domain renewal | $12 |
| Backblaze B2 (~20 GB stored, minimal egress) | $1.50 |
| Cloudflare Free / Tunnel / Tailscale free | $0 |
| Tile2Net annual GPU run (Lambda Labs A100, ~4 hr) | $5 |
| **Annual recurring total** | **~$45** |

### Year 1 total: ~$887. Year 2+: ~$45/year.

### What we did NOT need to buy
- Mapbox / MapTiler / Stadia subscriptions (replaced by self-hosted Protomaps PMTiles)
- PostGIS / managed Postgres (replaced by DuckDB + Parquet at rest, baked into PMTiles at run time)
- AWS / GCP hosting (replaced by mini PC + Cloudflare Tunnel)
- NearMap aerial subscription (replaced by NYS ITS free orthos)
- Esri ArcGIS Online (replaced by MapLibre + tippecanoe)

Comparable cloud deploy would cost $30–80/mo (~$360–960/yr).

---

## 14. Open Questions

To resolve before Phase 2 begins:

1. **Domain name** — `westchester-sidewalks.org`? `walkwestchester.org`? `wcsidewalks.org`? (User decision.)
2. **Tile2Net hardware** — rent GPU per run, or buy a used 3090 for the mini PC? (Renting is ~$5/yr; buying is $700 capex + heat + power. Lean rent.)
3. **Authoritative sidewalk coverage from Westchester GeoHub** — how complete is `sidewalks-1` actually? Pilot phase 2 task: pull and overlay against v5.3 to quantify the gap.
4. **NYS DOT crash data** — is FOIL street-level worth the friction? Alternative: NYC has free street-level Vision Zero data we can use along the southern border; aggregate by census tract for the rest.
5. **Mobile-first or desktop-first** — analytics on the existing project will tell us. Default: design desktop-first, validate mobile passes axe + Lighthouse, no separate mobile build.
6. **Branding** — is this a personal project, a "Westchester Sidewalks Initiative" pseudo-org, or pitched to NYMTC / county directly? Affects domain, footer text, sponsor logos.
7. **Open data license** — ODbL (to match OSM) is the safest choice. CC-BY-4.0 if we want academic re-use to be friction-free. (Recommend ODbL given OSM road network is the base.)
8. **Whether to include NYC border** — the existing FastAPI already serves NYC Planimetric for the Bronx-border edge. Recommend showing it grayed-out and labeled "outside Westchester" so users don't think we cover NYC.
9. **Acknowledgements** — credit DVRPC as the inspiration? (Recommended — courteous, builds civic-tech goodwill.) Credit Tile2Net? (Required by their citation request.)
10. **Phase ordering** — should we prove the deploy on the mini PC (phase 6) before building phases 3–5, to de-risk infrastructure? (Recommendation: yes — do a phase-1-only deploy as soon as phase 1 is done, then build phases 2–5 with the production target in mind.)

---

## Sources & References

- DVRPC Greater Philadelphia Pedestrian Portal — https://walk.dvrpc.org/
- DVRPC Sidewalk Gap Analysis Explorer — https://www.dvrpc.org/webmaps/sidewalk-gaps/
- DVRPC Sidewalk Priorities — https://www.dvrpc.org/webmaps/sidewalk-priorities/
- DVRPC network-routing (MIT) — https://github.com/dvrpc/network-routing
- DVRPC sidewalk-priorities (GPL-3.0) — https://github.com/dvrpc/sidewalk-priorities
- VIDA-NYU Tile2Net — https://github.com/VIDA-NYU/tile2net · https://news.mit.edu/2023/open-source-tool-mapping-sidewalks-0315
- Project Sidewalk (UW) — https://makeabilitylab.cs.washington.edu/project/sidewalk/
- MapLibre GL JS — https://maplibre.org/maplibre-gl-js/docs/
- PMTiles spec — https://docs.protomaps.com/pmtiles/
- Protomaps Basemaps — https://github.com/protomaps/basemaps · https://docs.protomaps.com/basemaps/downloads
- felt/tippecanoe — https://github.com/felt/tippecanoe
- Caddy v2 — https://caddyserver.com/docs/
- Cloudflare Tunnel — https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/
- Westchester County GeoHub — https://gis.westchestercountyny.gov/
- Westchester CADWMS MapServer — https://giswww.westchestergov.com/ArcGIS/rest/services/CADWMS/MapServer
- NYS GIS Clearinghouse Orthoimagery — https://gis.ny.gov/orthoimagery · https://gis.ny.gov/westchester-county-orthoimagery-downloads
- NYS GIS Clearinghouse LiDAR — https://gis.ny.gov/lidar
- NYC Planimetric Sidewalk — https://data.cityofnewyork.us/City-Government/Sidewalk/vfx9-tbb6
- US Census ACS 5-year — https://www.census.gov/data/developers/data-sets/acs-5year.html
- CDC SVI — https://www.atsdr.cdc.gov/place-health/
- EPA EJScreen — https://www.epa.gov/ejscreen
- CEJST (Justice40) — https://screeningtool.geoplatform.gov
- USDOT ETC Explorer — https://experience.arcgis.com/experience/0920984aa80a4362b8778d779b090723/
- NYSDOT Pedestrian Crash Data — https://www.dot.ny.gov/display/programs/pedestrian/safety-education/crash-data
- NHTSA FARS API — https://crashviewer.nhtsa.dot.gov/CrashAPI
- USDA Food Access Research Atlas — https://www.ers.usda.gov/data-products/food-access-research-atlas/download-the-data
- NYSED School Directory — https://www.p12.nysed.gov/irs/schoolDirectory/
- MTA GTFS (data.ny.gov) — https://data.ny.gov/Transportation/MTA-General-Transit-Feed-Specification-GTFS-Static/fgm6-ccue
- Transitland Bee-Line feed — https://www.transit.land/feeds/f-dr7-westchestercountybee~linesystem

---

**End of plan.**
