import type maplibregl from 'maplibre-gl';

// Westchester County municipal boundaries (6 cities + 19 towns + 23 villages = 48).
//
// Source: NYS GIS Clearinghouse — NYS_Civil_Boundaries MapServer
//   https://gisservices.its.ny.gov/arcgis/rest/services/NYS_Civil_Boundaries/MapServer
//   Layers: 4 (Cities), 5 (Towns), 7 (Villages); filter COUNTY = 'Westchester'
// Acquired 2026-05-28. ETL: Technical/src/etl/fetch_municipalities.py
//
// Properties on each feature use snake_case (set by the ETL): `name`, `type`
// (city/town/village), `county`, `fips_code`, `gnis_id`, `pop2020`,
// `area_sq_mi`. Labels read `name`.
//
// Rendering: thin dashed grey outline (no fill) so the boundaries read as
// context geography rather than competing with the sidewalk colour scale.
// Labels only at z11+ to avoid label-stack collisions at low zoom.

const COLOR_LINE = '#8C8C7A';     // muted warm grey — context, not foreground
const COLOR_LABEL = '#444444';
const COLOR_LABEL_HALO = '#FFFFFF';

export function addMunicipalityLayer(map: maplibregl.Map): void {
  map.addSource('municipalities', {
    type: 'geojson',
    data: '/data/municipalities.geojson',
    attribution:
      'Municipal boundaries © NYS GIS Program Office (NYS Civil Boundaries)',
  });

  // Insert all three muni layers BEFORE the basemap's 'road-label' layer.
  // This puts them beneath road labels (so street names stay legible) AND —
  // because the sidewalks layer is also inserted with beforeId='road-label'
  // *after* this function runs — beneath sidewalks-line as well. Result, from
  // bottom to top: basemap polygons → munis (fill/line/label) → sidewalks-line
  // → road-label.
  const beforeId = 'road-label';

  // Invisible fill — present so future hover/click interactions have a hit
  // target without re-querying the source. Keeps the visual unchanged.
  map.addLayer({
    id: 'municipalities-fill',
    type: 'fill',
    source: 'municipalities',
    paint: {
      'fill-color': 'rgba(0,0,0,0)',
      'fill-outline-color': 'rgba(0,0,0,0)',
    },
  }, beforeId);

  map.addLayer({
    id: 'municipalities-line',
    type: 'line',
    source: 'municipalities',
    paint: {
      'line-color': COLOR_LINE,
      'line-width': [
        'interpolate',
        ['linear'],
        ['zoom'],
        8, 0.6,
        13, 1.4,
      ],
      'line-dasharray': [4, 2],
      'line-opacity': 0.7,
    },
  }, beforeId);

  map.addLayer({
    id: 'municipalities-label',
    type: 'symbol',
    source: 'municipalities',
    minzoom: 11,
    layout: {
      'text-field': ['get', 'name'],
      'text-font': ['Noto Sans Regular'],
      'text-size': [
        'interpolate',
        ['linear'],
        ['zoom'],
        11, 11,
        14, 14,
      ],
      'text-letter-spacing': 0.05,
      'text-transform': 'uppercase',
      'text-padding': 4,
    },
    paint: {
      'text-color': COLOR_LABEL,
      'text-halo-color': COLOR_LABEL_HALO,
      'text-halo-width': 1.5,
    },
  }, beforeId);
}
