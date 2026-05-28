import type maplibregl from 'maplibre-gl';
import { store } from '../state/store';

// Task 1.5c — Municipality dropdown filter.
//
// Branch decision: the PMTiles vector_layer `sidewalks` exposes only
// {coverage_type, has_left, has_right, left_pct, right_pct, road_id,
// road_length_ft} — there is NO `municipality` attribute per segment
// (verified 2026-05-28 via `pmtiles show --metadata`).
//
// So we cannot do `map.setFilter('sidewalks-line', ['==', ['get','municipality'], name])`.
// Instead (Branch B) we:
//   1. Fly the camera to the selected municipality's bbox.
//   2. Highlight that municipality polygon via a dedicated 'municipalities-highlight'
//      fill layer driven by `name`.
// Per-segment municipality tagging is a Phase 2 ETL task.

// Compute a polygon/MultiPolygon feature's bbox without pulling in @turf/bbox
// (the dataset is small + fixed). Recursively visits any nested coordinate array.
function bboxOfFeature(feature: GeoJSON.Feature): [number, number, number, number] {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  const visit = (coords: unknown): void => {
    if (!Array.isArray(coords)) return;
    if (typeof coords[0] === 'number' && typeof coords[1] === 'number') {
      const x = coords[0] as number;
      const y = coords[1] as number;
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
      return;
    }
    for (const c of coords) visit(c);
  };
  visit((feature.geometry as { coordinates: unknown }).coordinates);
  return [minX, minY, maxX, maxY];
}

interface MuniEntry {
  name: string;
  bbox: [number, number, number, number];
}

export async function initFilters(map: maplibregl.Map): Promise<void> {
  const res = await fetch('/data/municipalities.geojson');
  const geojson = (await res.json()) as GeoJSON.FeatureCollection;
  const munis: MuniEntry[] = geojson.features
    .map((f) => ({
      name: String(f.properties?.name ?? ''),
      bbox: bboxOfFeature(f),
    }))
    .filter((m) => m.name)
    .sort((a, b) => a.name.localeCompare(b.name));

  const sidebar = document.getElementById('sidebar');
  if (!sidebar) {
    throw new Error('#sidebar element not found in DOM');
  }

  const panel = document.createElement('div');
  panel.id = 'filters-panel';
  panel.innerHTML = `
    <h4 class="panel-title">Filter</h4>
    <label class="filter-label" for="muni-filter">
      Municipality
      <select id="muni-filter">
        <option value="">All (${munis.length})</option>
        ${munis.map((m) => `<option value="${m.name}">${m.name}</option>`).join('')}
      </select>
    </label>
    <label class="filter-label" for="coverage-filter">
      Coverage
      <select id="coverage-filter">
        <option value="">All</option>
        <option value="none">No sidewalk</option>
        <option value="one_side">One side</option>
        <option value="both_sides">Both sides</option>
      </select>
    </label>
  `;

  // Insert after the #layer-toggles panel so order is: Layers, Filter, Popup.
  const toggles = document.getElementById('layer-toggles');
  if (toggles && toggles.nextSibling) {
    sidebar.insertBefore(panel, toggles.nextSibling);
  } else if (toggles) {
    sidebar.appendChild(panel);
  } else {
    sidebar.prepend(panel);
  }

  const select = panel.querySelector<HTMLSelectElement>('#muni-filter');
  if (!select) throw new Error('muni-filter select missing after innerHTML write');
  select.addEventListener('change', () => {
    store.setMunicipality(select.value || null);
  });

  const covSelect = panel.querySelector<HTMLSelectElement>('#coverage-filter');
  if (!covSelect) throw new Error('coverage-filter select missing after innerHTML write');
  covSelect.addEventListener('change', () => {
    const v = covSelect.value as '' | 'none' | 'one_side' | 'both_sides';
    store.setCoverageType(v === '' ? null : v);
  });

  // Dedicated highlight layer painted above the invisible muni fill but below
  // sidewalks-line, so the highlight tint sits under the colored sidewalk lines.
  if (!map.getLayer('municipalities-highlight')) {
    map.addLayer(
      {
        id: 'municipalities-highlight',
        type: 'fill',
        source: 'municipalities',
        paint: {
          'fill-color': 'rgba(26, 107, 62, 0.12)',
          'fill-outline-color': '#1A6B3E',
        },
        filter: ['==', ['get', 'name'], '__none__'],
      },
      'sidewalks-line',
    );
  }

  // Apply store -> map (and DOM). Subscribing lets 1.5e drive the dropdown
  // from a URL hash later without duplicating logic.
  const apply = (): void => {
    // Municipality flyTo + highlight (Branch B, unchanged from 1.5c).
    const muni = store.get().filters.municipality;
    if (muni) {
      map.setFilter('municipalities-highlight', ['==', ['get', 'name'], muni]);
      const hit = munis.find((m) => m.name === muni);
      if (hit) {
        map.fitBounds(hit.bbox, { padding: 60, duration: 800, maxZoom: 14 });
      }
    } else {
      map.setFilter('municipalities-highlight', ['==', ['get', 'name'], '__none__']);
    }

    // Coverage class — the real attribute filter on sidewalks-line.
    // Phase 2 will compose this with a real per-segment municipality filter.
    const cov = store.get().filters.coverageType;
    if (cov) {
      map.setFilter('sidewalks-line', ['==', ['get', 'coverage_type'], cov]);
    } else {
      map.setFilter('sidewalks-line', null);
    }

    if (select.value !== (muni ?? '')) select.value = muni ?? '';
    if (covSelect.value !== (cov ?? '')) covSelect.value = cov ?? '';
  };
  store.subscribe(apply);
  apply();
}
