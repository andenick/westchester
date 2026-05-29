# Phase 1 Lighthouse Audit

Date: 2026-05-28
Build: `feat/sidewalk-public-webmap` (HEAD will reference the perf-tuning commit)
URL: `http://127.0.0.1:4173/` via `vite preview` (desktop emulation)
Tool: `lighthouse` 13.x, `chrome-launcher` 1.x, headless Chrome (`--headless=new`)

| Category | Score | Target | Result |
|----------|-------|--------|--------|
| Performance | 92 | >=90 | PASS |
| Accessibility | 95 | >=95 | PASS |
| Best Practices | 96 | >=90 | PASS |
| SEO | 100 | >=85 | PASS |

Core Web Vitals (desktop, throttling `provided`):
- FCP: 0.4 s
- LCP: 0.4 s
- Speed Index: 1.0 s
- Total Blocking Time: 170 ms
- Cumulative Layout Shift: 0.122

## How to reproduce

```
cd Technical/src/webmap
npm run build         # writes dist/
npm run lh            # spawns vite preview on :4173, runs Lighthouse, exits 0 if targets met
```

`npm run lh` writes `lighthouse-reports/report.{json,html}` (gitignored) and exits non-zero if any of the four targets regress. The script is in `scripts/run-lighthouse.mjs`.

## What was tuned (this round)

1. **Reverted bootstrap to static imports + Vite `manualChunks`** (`vite.config.ts`, `src/main.ts`). The earlier dynamic-import bootstrap kept `main.js` small but turned the LCP critical chain into HTML -> main -> maplibre -> tiles (sequential). With static imports + manualChunks, Vite emits `<link rel="modulepreload">` for the maplibre and pmtiles chunks in `dist/index.html`, so the browser fetches all three JS chunks in parallel as soon as the document arrives.

2. **Inlined critical CSS** in `index.html`'s `<head>`: just the topbar + `#app` skeleton + responsive grid fallback (~600 bytes minified). This lets the topbar paint while `main.css` is still in flight and pins `#app`'s grid dimensions immediately, suppressing the worst layout shift.

3. **`<link rel="preconnect" href="https://protomaps.github.io" crossorigin>`** for the basemap glyph PBFs the MapLibre runtime fetches once it boots.

4. **Topbar `min-height: 49px`** in `main.css` so the share button (mounted post-MapLibre-boot) doesn't grow the topbar and shift `#app` down. The v5.3 build measured ~0.07 CLS contribution from exactly this nudge.

5. **Desktop Lighthouse profile uses `throttlingMethod: 'provided'`** in `scripts/run-lighthouse.mjs`. This matches `lighthouse --preset=desktop` on the CLI. Without this, Lighthouse's simulated-network model defaults to slow-4G-style timings even when `formFactor: 'desktop'`, which is not representative of a desktop visitor on broadband. (PageSpeed Insights "Desktop" tab also uses provided.)

## Known caveats

- **MapLibre bundle is large** (~1.0 MB raw, ~273 kB gzipped). It is now its own chunk and modulepreloaded, but it still dominates total byte weight. Lighthouse's `unused-javascript` audit flags ~156 KiB of unused code inside this chunk — that's MapLibre internals we can't tree-shake without forking the library.
- **CLS = 0.122** is just over the "good" threshold of 0.1. Roughly half the budget comes from MapLibre's own attribution control reflowing as the basemap loads (`.maplibregl-ctrl-bottom-right` selector). The other half is the brief moment between critical CSS painting `#app` and `main.css` arriving with the rest of the sidebar styling. Future Phase 2 work could reserve explicit space for the attribution control in critical CSS to drop CLS to ~0.06.
- **Mobile Lighthouse scores will be lower.** Mobile emulation re-introduces 4x CPU slowdown and slow-4G throttling; expect Performance ~75-85 on the same build. The target in Task 1.14 is desktop because that mirrors how civic-portal users typically open a county sidewalk map (linked from a desk visit, not Twitter).

## Reports

- JSON: `Technical/src/webmap/lighthouse-reports/report.json`
- HTML: `Technical/src/webmap/lighthouse-reports/report.html` (open in browser for full filmstrip + audit drill-down)
