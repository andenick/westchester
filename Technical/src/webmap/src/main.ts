import type maplibregl from 'maplibre-gl';
import { initMap } from './map';
import { addMunicipalityLayer } from './layers/municipalities';
import { addSidewalkLayer } from './layers/sidewalks';
import { addOverlayLayers } from './layers/overlays';
import { initSidebar } from './ui/sidebar';
import { initLegend } from './ui/legend';
import { initLayerToggles } from './ui/layer-toggles';
import { initOverlaysPanel } from './ui/overlays-panel';
import { initFilters } from './ui/filters';
import { initSearch } from './ui/search';
import { initShare } from './ui/share';
import { initMobileDrawer } from './ui/mobile-drawer';
import { initStatsPanel } from './ui/stats';
import { readHashIntoStore, bindHashSync } from './state/hash';
import './styles/main.css';

// Static imports + vite manualChunks (see vite.config.ts) split MapLibre and
// pmtiles into their own bundles AND make vite emit <link rel="modulepreload">
// hints in the built index.html — so the browser fetches main.js, maplibre.js
// and pmtiles.js IN PARALLEL on first paint instead of discovering each one
// sequentially via dynamic import. The earlier dynamic-import bootstrap turned
// the LCP critical chain into HTML -> main -> maplibre -> tiles (slow). Now
// the chain is just HTML -> [main || maplibre || pmtiles] -> tiles.

// Read the URL hash BEFORE the store is observed by UI components so the first
// render uses the restored state. The map's own viewport (z/lat/lng) is still
// owned by MapLibre's `hash: true`; we only read &layers / &muni / &cov here.
readHashIntoStore();

const map = initMap('map');

map.on('load', () => {
  // Order matters: municipality outlines render beneath sidewalks so the
  // colour-coded coverage lines always sit on top of the context geography.
  addMunicipalityLayer(map);
  addSidewalkLayer(map);
  // Overlay fills/points are inserted with beforeId 'sidewalks-line', so they
  // sit beneath the sidewalk lines (which stay on top) but above municipalities.
  addOverlayLayers(map);
  initSidebar(map);       // creates #sidebar-popup container
  initLayerToggles(map);  // prepends #layer-toggles panel above the popup
  // initFilters is async (fetches /data/municipalities.geojson) but the map.on
  // handler stays sync — fire-and-forget; UI appears as soon as the fetch
  // resolves. Errors propagate to console for diagnostics.
  void initFilters(map)
    .then(() => {
      // Overlays panel mounts after #filters-panel, so init it once filters
      // have injected that anchor into the DOM.
      initOverlaysPanel(map);
      // Bind hash sync AFTER filters init so the first writeHash() reflects
      // the post-restore state and the dropdowns are present in the DOM.
      bindHashSync(map);
    })
    .catch((err) => console.error('initFilters failed', err));
  initSearch(map);
  initLegend();
  initShare();
  initMobileDrawer();
  void initStatsPanel();
});

// Expose the map instance in dev and test builds so Playwright can introspect
// layer/source state without scraping the canvas. Never exposed in prod builds.
if (import.meta.env.DEV || import.meta.env.MODE === 'test') {
  (window as unknown as { __map: maplibregl.Map }).__map = map;
}
