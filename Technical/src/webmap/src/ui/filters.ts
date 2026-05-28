import type maplibregl from 'maplibre-gl';
import type { FilterSpecification } from 'maplibre-gl';
import { store } from '../state/store';

// Task 1.5c — Municipality dropdown filter (Branch A as of Task 2.6b).
//
// The v6 PMTiles vector_layer `sidewalks` now carries a per-segment
// `municipality` attribute, so the dropdown does REAL attribute filtering
// (Branch A): we compose a single ['all', ...] filter on `sidewalks-line`
// combining municipality + coverage_type.
//
// We ALSO keep the Branch B niceties on muni select:
//   1. Fly the camera to the selected municipality's bbox.
//   2. Highlight that municipality polygon via a dedicated 'municipalities-highlight'
//      fill layer driven by `name`.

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

    // Composite attribute filter on sidewalks-line (Branch A): municipality
    // and coverage_type combined under a single ['all', ...] clause. Clearing
    // both dropdowns resets the filter to null (show everything).
    const cov = store.get().filters.coverageType;
    const clauses: unknown[] = ['all'];
    if (muni) clauses.push(['==', ['get', 'municipality'], muni]);
    if (cov) clauses.push(['==', ['get', 'coverage_type'], cov]);
    map.setFilter(
      'sidewalks-line',
      clauses.length > 1 ? (clauses as unknown as FilterSpecification) : null,
    );

    if (select.value !== (muni ?? '')) select.value = muni ?? '';
    if (covSelect.value !== (cov ?? '')) covSelect.value = cov ?? '';
  };
  store.subscribe(apply);
  apply();
}
