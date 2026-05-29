import type maplibregl from 'maplibre-gl';

// Equity / demographic / destination overlays (Task 3.E1).
//
// Four vector sources back these layers:
//   demographics   → block-group polygons (overlays-demographics.pmtiles)
//   equity         → equity_tracts + equity_bg (overlays-equity.pmtiles)
//   destinations   → schools / metronorth / parks point layers
//   crashes        → pedestrian crashes (placeholder, mostly empty)
//
// All overlay layers are inserted BENEATH 'sidewalks-line' (beforeId) so the
// colour-coded sidewalk lines always remain on top. Every layer starts hidden
// (visibility: none); the overlays panel toggles them on demand. Only ONE
// choropleth fill is ever visible at a time (enforced in the panel + store).

const BEFORE = 'sidewalks-line';

// Sequential blue ramp (ColorBrewer Blues) for 0-100 percent / percentile vars.
// Stops are [value, color] pairs spanning the 0-100 domain.
const BLUE_RAMP_0_100: Array<number | string> = [
  0, '#F7FBFF',
  20, '#C6DBEF',
  40, '#6BAED6',
  60, '#3182BD',
  80, '#08519C',
  100, '#08306B',
];

// Green sequential ramp for median income (domain ~ $30k - $250k).
const INCOME_RAMP: Array<number | string> = [
  30000, '#EDF8E9',
  80000, '#A1D99B',
  130000, '#41AB5D',
  190000, '#238B45',
  250000, '#00441B',
];

const CEJST_TRUE = 'rgba(107, 45, 92, 0.55)'; // #6B2D5C semi-transparent

// Bivariate priority palette (Task 3.E2) — a Stevens-style 2x2 matrix keyed on
// [coverage_gap_class] x [cejst_disadvantaged]. coverage_gap_class is derived
// per tract by src/etl/add_tract_coverage.py (0 = well covered, 1 = low
// coverage, -1 = unknown). The high-priority cell — LOW coverage AND
// disadvantaged — is the dark purple corner.
//
//                       not disadvantaged        disadvantaged
//   well covered        light grey  #E8E8E8      light pink  #C879A6
//   low coverage        light blue  #82BAD0      dark purple #5A3A7A
export const BIVARIATE_CELLS = {
  lowGrey: '#E8E8E8',     // covered + not disadvantaged
  pink: '#C879A6',        // covered + disadvantaged
  blue: '#82BAD0',        // low coverage + not disadvantaged
  priority: '#5A3A7A',    // low coverage + disadvantaged  <-- the gap-priority cell
} as const;

function bivariateFillColor(): maplibregl.ExpressionSpecification {
  const dis = ['==', ['get', 'cejst_disadvantaged'], true];
  const lowCov = ['==', ['get', 'coverage_gap_class'], 1];
  return [
    'case',
    // unknown coverage -> transparent (no road network joined to the tract)
    ['==', ['get', 'coverage_gap_class'], -1], 'rgba(0,0,0,0)',
    ['all', lowCov, dis], BIVARIATE_CELLS.priority,
    ['all', lowCov, ['!', dis]], BIVARIATE_CELLS.blue,
    ['all', ['!', lowCov], dis], BIVARIATE_CELLS.pink,
    BIVARIATE_CELLS.lowGrey,
  ] as unknown as maplibregl.ExpressionSpecification;
}

// Variable metadata for the demographics choropleth. `domain` drives the ramp
// interpolation; `ramp` is the colour ladder; `kind` distinguishes percent
// vars (0-100, blue) from income (green, dollar domain).
export interface DemographicVarMeta {
  label: string;
  kind: 'percent' | 'income';
}

export const DEMOGRAPHIC_VARS: Record<string, DemographicVarMeta> = {
  pct_poverty: { label: 'Poverty rate', kind: 'percent' },
  pct_no_vehicle: { label: 'No vehicle access', kind: 'percent' },
  pct_walk_commute: { label: 'Walk to work', kind: 'percent' },
  pct_disability: { label: 'Disability (tract-level)', kind: 'percent' },
  pct_senior: { label: 'Age 65+', kind: 'percent' },
  pct_minority: { label: 'People of color', kind: 'percent' },
  pct_lep: { label: 'Limited English', kind: 'percent' },
  median_income: { label: 'Median household income', kind: 'income' },
};

// Build a data-driven fill-color interpolate expression for the given variable.
function demographicFillColor(varName: string): maplibregl.ExpressionSpecification {
  const meta = DEMOGRAPHIC_VARS[varName] ?? DEMOGRAPHIC_VARS.pct_poverty;
  const ramp = meta.kind === 'income' ? INCOME_RAMP : BLUE_RAMP_0_100;
  return [
    'interpolate',
    ['linear'],
    ['to-number', ['get', varName]],
    ...ramp,
  ] as unknown as maplibregl.ExpressionSpecification;
}

function blueChoroplethColor(varName: string): maplibregl.ExpressionSpecification {
  return [
    'interpolate',
    ['linear'],
    ['to-number', ['get', varName]],
    ...BLUE_RAMP_0_100,
  ] as unknown as maplibregl.ExpressionSpecification;
}

// Categorical hue ramp for the connectivity islands. island_miles drives a
// big/small split (large connected networks pop; tiny fragments grey out), and
// island_id modulo selects a hue so neighbouring islands tend to differ.
const ISLAND_HUES = [
  '#1F77B4', '#FF7F0E', '#2CA02C', '#D62728',
  '#9467BD', '#8C564B', '#E377C2', '#17BECF',
];

function islandLineColor(): maplibregl.ExpressionSpecification {
  // Tiny fragments (< 1 mile) -> grey. Larger islands -> a hue from the ramp,
  // chosen by island_id % ISLAND_HUES.length.
  const hueMatch: unknown[] = ['match', ['%', ['to-number', ['get', 'island_id']], ISLAND_HUES.length]];
  ISLAND_HUES.forEach((c, i) => hueMatch.push(i, c));
  hueMatch.push(ISLAND_HUES[0]); // default hue
  return [
    'case',
    ['<', ['to-number', ['get', 'island_miles']], 1], '#9AA0A6',
    hueMatch,
  ] as unknown as maplibregl.ExpressionSpecification;
}

// Red -> yellow -> green ramp over sidewalk_score (0..1) for transit walksheds.
function walkshedFillColor(): maplibregl.ExpressionSpecification {
  return [
    'interpolate',
    ['linear'],
    ['to-number', ['get', 'sidewalk_score']],
    0, '#D73027',
    0.25, '#FC8D59',
    0.5, '#FEE08B',
    0.75, '#91CF60',
    1, '#1A9850',
  ] as unknown as maplibregl.ExpressionSpecification;
}

export function addOverlayLayers(map: maplibregl.Map): void {
  // --- Sources -------------------------------------------------------------
  map.addSource('demographics', {
    type: 'vector',
    url: 'pmtiles:///data/overlays-demographics.pmtiles',
    attribution: 'U.S. Census Bureau, American Community Survey (ACS) 5-year',
  });
  map.addSource('equity', {
    type: 'vector',
    url: 'pmtiles:///data/overlays-equity.pmtiles',
    attribution:
      'CDC/ATSDR SVI · EPA EJScreen · CEQ CEJST · HUD low-mod income',
  });
  map.addSource('destinations', {
    type: 'vector',
    url: 'pmtiles:///data/overlays-destinations.pmtiles',
    attribution:
      'Westchester County GIS · Metro-North · NYS parks · Bee-Line bus stops © Westchester County (open data)',
  });
  map.addSource('crashes', {
    type: 'vector',
    url: 'pmtiles:///data/overlays-crashes.pmtiles',
    attribution: 'NHTSA FARS (pedestrian fatalities)',
  });
  // Network-analysis overlays (Task 4.B): connectivity islands + transit
  // walksheds. Layers: 'islands' (sidewalk edges w/ island_id, island_miles) and
  // 'walksheds' (Metro-North walkshed polygons w/ sidewalk_score).
  map.addSource('analysis', {
    type: 'vector',
    url: 'pmtiles:///data/overlays-analysis.pmtiles',
    attribution: 'Westchester sidewalk network analysis (Phase 4)',
  });

  // --- Demographics choropleth --------------------------------------------
  map.addLayer(
    {
      id: 'ov-demographics',
      type: 'fill',
      source: 'demographics',
      'source-layer': 'demographics',
      layout: { visibility: 'none' },
      paint: {
        'fill-color': demographicFillColor('pct_poverty'),
        'fill-opacity': 0.7,
        'fill-outline-color': 'rgba(255,255,255,0.4)',
      },
    },
    BEFORE,
  );

  // --- Equity choropleths --------------------------------------------------
  map.addLayer(
    {
      id: 'ov-svi',
      type: 'fill',
      source: 'equity',
      'source-layer': 'equity_tracts',
      layout: { visibility: 'none' },
      paint: {
        'fill-color': blueChoroplethColor('svi_overall'),
        'fill-opacity': 0.7,
        'fill-outline-color': 'rgba(255,255,255,0.4)',
      },
    },
    BEFORE,
  );

  map.addLayer(
    {
      id: 'ov-cejst',
      type: 'fill',
      source: 'equity',
      'source-layer': 'equity_tracts',
      layout: { visibility: 'none' },
      paint: {
        // Categorical: disadvantaged tracts tinted; others transparent.
        'fill-color': [
          'case',
          ['==', ['get', 'cejst_disadvantaged'], true], CEJST_TRUE,
          'rgba(0,0,0,0)',
        ],
        'fill-opacity': 1,
        'fill-outline-color': 'rgba(107, 45, 92, 0.6)',
      },
    },
    BEFORE,
  );

  map.addLayer(
    {
      id: 'ov-hudlmi',
      type: 'fill',
      source: 'equity',
      'source-layer': 'equity_bg',
      layout: { visibility: 'none' },
      paint: {
        'fill-color': blueChoroplethColor('low_mod_pct'),
        'fill-opacity': 0.7,
        'fill-outline-color': 'rgba(255,255,255,0.4)',
      },
    },
    BEFORE,
  );

  // --- Bivariate priority (gap x disadvantage) -----------------------------
  // A 2x2 matrix over coverage_gap_class x cejst_disadvantaged (both on the
  // equity_tracts layer). Like the other choropleths it sits beneath the
  // sidewalk lines so the gap segments stay readable on top.
  map.addLayer(
    {
      id: 'ov-bivariate',
      type: 'fill',
      source: 'equity',
      'source-layer': 'equity_tracts',
      layout: { visibility: 'none' },
      paint: {
        'fill-color': bivariateFillColor(),
        'fill-opacity': 0.7,
        'fill-outline-color': 'rgba(255,255,255,0.4)',
      },
    },
    BEFORE,
  );

  // --- Network-analysis overlays ------------------------------------------
  // Islands of connectivity: each contiguous sidewalk network drawn in its own
  // colour. Small fragments (< 1 mi) are greyed so the eye is drawn to the few
  // large connected networks; everything else cycles through a categorical hue
  // ramp keyed on island_id (modulo) so adjacent islands tend to differ.
  map.addLayer(
    {
      id: 'ov-islands',
      type: 'line',
      source: 'analysis',
      'source-layer': 'islands',
      layout: { visibility: 'none', 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-width': ['interpolate', ['linear'], ['zoom'], 10, 1, 16, 3],
        'line-opacity': 0.85,
        'line-color': islandLineColor(),
      },
    },
    BEFORE,
  );

  // Transit walksheds: Metro-North 1-mile network walkshed polygons tinted by
  // sidewalk_score (0 = red, poor pedestrian access; 1 = green, well covered).
  map.addLayer(
    {
      id: 'ov-walksheds',
      type: 'fill',
      source: 'analysis',
      'source-layer': 'walksheds',
      layout: { visibility: 'none' },
      paint: {
        'fill-color': walkshedFillColor(),
        'fill-opacity': 0.45,
        'fill-outline-color': 'rgba(0,0,0,0.4)',
      },
    },
    BEFORE,
  );

  // --- Destination point layers -------------------------------------------
  const destRadius: maplibregl.ExpressionSpecification = [
    'interpolate',
    ['linear'],
    ['zoom'],
    9, 3,
    16, 6,
  ];
  const addPoints = (id: string, sourceLayer: string, color: string): void => {
    // Points are added WITHOUT a beforeId so they sit ABOVE 'sidewalks-line'
    // (markers must be visible + clickable over the coverage lines). Only the
    // choropleth FILLS go beneath the sidewalks.
    map.addLayer({
      id,
      type: 'circle',
      source: 'destinations',
      'source-layer': sourceLayer,
      layout: { visibility: 'none' },
      paint: {
        'circle-radius': destRadius,
        'circle-color': color,
        'circle-stroke-color': '#FFFFFF',
        'circle-stroke-width': 1,
        'circle-opacity': 0.9,
      },
    });
  };
  addPoints('ov-schools', 'schools', '#0072B2');
  addPoints('ov-metronorth', 'metronorth', '#CC79A7');
  addPoints('ov-parks', 'parks', '#009E73');
  addPoints('ov-beeline', 'beeline', '#E69F00'); // Bee-Line bus stops (amber)

  // --- Crashes (mostly empty placeholder) ---------------------------------
  // Also above 'sidewalks-line' (no beforeId) so crash points are visible.
  map.addLayer({
    id: 'ov-crashes',
    type: 'circle',
    source: 'crashes',
    'source-layer': 'crashes',
    layout: { visibility: 'none' },
    filter: ['!=', ['get', 'placeholder'], true],
    paint: {
      'circle-radius': destRadius,
      'circle-color': '#D55E00',
      'circle-stroke-color': '#FFFFFF',
      'circle-stroke-width': 1,
      'circle-opacity': 0.9,
    },
  });
}

// Swap the demographics choropleth ramp + domain for a different variable.
export function setDemographicVariable(map: maplibregl.Map, varName: string): void {
  if (!map.getLayer('ov-demographics')) return;
  map.setPaintProperty('ov-demographics', 'fill-color', demographicFillColor(varName));
}
