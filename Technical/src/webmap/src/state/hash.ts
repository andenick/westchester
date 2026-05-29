import type maplibregl from 'maplibre-gl';
import {
  store,
  type CoverageType,
  type ChoroplethKey,
  type DestinationKey,
  type AnalysisKey,
} from './store';

// Task 1.5e — URL-hash state sync.
//
// MapLibre's `hash: true` option writes/reads only the viewport portion
// (`#<z>/<lat>/<lng>[/<bearing>[/<pitch>]]`). We extend the hash with extra
// `&key=value` params after the viewport:
//
//   #13/41.05/-73.78&layers=s,m&muni=Yonkers&cov=none
//
// MapLibre 5.x splits the hash by `/` to parse the viewport tuple. Because
// `&` is not `/`, the viewport tuple's last token becomes e.g. `-73.78&layers=s,m`
// — which would break Number() parsing. To stay safe, we treat the FIRST `&`
// as the boundary between MapLibre's viewport and our params: we read the
// viewport segment ourselves and let MapLibre keep ownership of its own writes.
//
// In practice MapLibre re-writes the hash on every moveend; our writer runs
// after it and re-appends the &params. We verified manually (see commit body):
// MapLibre tolerates the &params on initial load because it ignores tokens
// beyond what it understands, but it WILL strip them on the next moveend.
// That's why we re-append them via the `moveend` listener.

const HASH_PARAM_KEYS = ['layers', 'muni', 'cov', 'ov', 'dest', 'crash', 'an'] as const;
type HashParamKey = (typeof HASH_PARAM_KEYS)[number];

interface HashParams {
  layers?: string;
  muni?: string;
  cov?: string;
  ov?: string;    // active choropleth, e.g. "demographics:pct_poverty", "svi", "priority"
  dest?: string;  // csv of active destination layers, e.g. "schools,parks"
  crash?: string; // "1" when crashes on
  an?: string;    // csv of active analysis overlays, e.g. "islands,walksheds"
}

const DEST_KEYS: DestinationKey[] = ['schools', 'metronorth', 'parks', 'beeline'];
const ANALYSIS_KEYS: AnalysisKey[] = ['islands', 'walksheds'];
const CHOROPLETH_KEYS: ChoroplethKey[] = [
  'none', 'demographics', 'svi', 'cejst', 'hudlmi', 'priority',
];

function parseHash(hash: string): { viewport: string; params: HashParams } {
  const raw = hash.startsWith('#') ? hash.slice(1) : hash;
  const ampIdx = raw.indexOf('&');
  const viewport = ampIdx === -1 ? raw : raw.slice(0, ampIdx);
  const rest = ampIdx === -1 ? '' : raw.slice(ampIdx + 1);
  const params: HashParams = {};
  for (const pair of rest.split('&').filter(Boolean)) {
    const eqIdx = pair.indexOf('=');
    const k = eqIdx === -1 ? pair : pair.slice(0, eqIdx);
    const v = eqIdx === -1 ? '' : pair.slice(eqIdx + 1);
    if ((HASH_PARAM_KEYS as readonly string[]).includes(k)) {
      params[k as HashParamKey] = decodeURIComponent(v);
    }
  }
  return { viewport, params };
}

function buildParams(): string {
  const s = store.get();
  const layers: string[] = [];
  if (s.layers.sidewalks) layers.push('s');
  if (s.layers.municipalities) layers.push('m');
  const parts: string[] = [];
  // Always emit `layers=` so an explicit empty value disables all layers
  // (distinguishable from "param absent" => default-on).
  parts.push('layers=' + layers.join(','));
  if (s.filters.municipality) {
    parts.push('muni=' + encodeURIComponent(s.filters.municipality));
  }
  if (s.filters.coverageType) {
    parts.push('cov=' + s.filters.coverageType);
  }

  // --- Overlays --------------------------------------------------------------
  const ov = s.overlays;
  // Active choropleth. Demographics carries its variable as ov=demographics:<var>.
  if (ov.choropleth !== 'none') {
    const val =
      ov.choropleth === 'demographics'
        ? `demographics:${ov.demographicVar}`
        : ov.choropleth;
    parts.push('ov=' + val);
  }
  // Active destination point layers as a csv.
  const dest = DEST_KEYS.filter((k) => ov.destinations[k]);
  if (dest.length > 0) {
    parts.push('dest=' + dest.join(','));
  }
  if (ov.crashes) {
    parts.push('crash=1');
  }
  // Active network-analysis overlays as a csv.
  const an = ANALYSIS_KEYS.filter((k) => ov.analysis[k]);
  if (an.length > 0) {
    parts.push('an=' + an.join(','));
  }
  return parts.join('&');
}

function writeHash(): void {
  const { viewport } = parseHash(window.location.hash);
  const params = buildParams();
  const newHash = '#' + (viewport ? viewport + '&' : '') + params;
  if (window.location.hash === newHash) return;
  // replaceState avoids polluting Back-button history on every store change.
  window.history.replaceState(
    null,
    '',
    window.location.pathname + window.location.search + newHash,
  );
}

/**
 * Parse the current URL hash and push any recognized params into the store.
 * Call BEFORE UI init so the first render observes the restored state.
 */
export function readHashIntoStore(): void {
  const { params } = parseHash(window.location.hash);
  if (params.layers !== undefined) {
    const set = new Set(params.layers.split(',').filter(Boolean));
    store.setLayer('sidewalks', set.has('s'));
    store.setLayer('municipalities', set.has('m'));
  }
  if (params.muni !== undefined) {
    store.setMunicipality(params.muni || null);
  }
  if (params.cov !== undefined) {
    if (params.cov === '') {
      store.setCoverageType(null);
    } else if (['none', 'one_side', 'both_sides'].includes(params.cov)) {
      store.setCoverageType(params.cov as CoverageType);
    }
  }

  // --- Overlays --------------------------------------------------------------
  if (params.ov !== undefined) {
    if (params.ov === '') {
      store.setChoropleth('none');
    } else {
      const [key, varName] = params.ov.split(':');
      if ((CHOROPLETH_KEYS as string[]).includes(key)) {
        store.setChoropleth(key as ChoroplethKey);
        if (key === 'demographics' && varName) {
          store.setDemographicVar(varName);
        }
      }
    }
  }
  if (params.dest !== undefined) {
    const set = new Set(params.dest.split(',').filter(Boolean));
    DEST_KEYS.forEach((k) => store.setDestination(k, set.has(k)));
  }
  if (params.crash !== undefined) {
    store.setCrashes(params.crash === '1' || params.crash === 'true');
  }
  if (params.an !== undefined) {
    const set = new Set(params.an.split(',').filter(Boolean));
    ANALYSIS_KEYS.forEach((k) => store.setAnalysis(k, set.has(k)));
  }
}

/**
 * Begin writing the URL hash on every store change and on every map moveend.
 * The moveend hook is essential: MapLibre rewrites the viewport portion of the
 * hash on each moveend and would otherwise wipe our &params.
 */
export function bindHashSync(map: maplibregl.Map): void {
  store.subscribe(writeHash);
  map.on('moveend', writeHash);
  // Re-read the hash if it changes externally (e.g. a same-document hash-only
  // navigation, browser Back/Forward, or a shared in-app link). On a full
  // page load main.ts calls readHashIntoStore() at module top so this is
  // belt-and-suspenders for hashchange-only navigations.
  window.addEventListener('hashchange', () => {
    readHashIntoStore();
  });
  // Initial write so &params are visible immediately after init even before
  // the user interacts (covers the "initial hash includes layers=" test).
  writeHash();
}
