import type maplibregl from 'maplibre-gl';

// Wong (2011) colorblind-safe palette, 3-class coverage.
// Hex values are taken from Wong's Nature Methods note "Points of view:
// Color blindness" and chosen so that the most-deficient (no-coverage)
// roads carry the most attention-grabbing hue.
const COLOR_NO = '#D55E00'; // vermilion    — no sidewalk on either side
const COLOR_ONE = '#E69F00'; // orange       — sidewalk on exactly one side
const COLOR_BOTH = '#009E73'; // bluish green — sidewalk on both sides
const COLOR_UNKNOWN = '#CCCCCC'; // grey fallback (should not appear in practice)

// coverage_type values present in the PMTiles tilestats:
//   ["both_sides", "none", "one_side"]
// The analyzer source (Technical/src/data_importers/countywide_sidewalk_analyzer.py)
// emits exactly these three strings; no per-side ("one_side_left/right") split exists.
//
// v6 (Task 2.6b) added a per-segment `confidence` field
// (high / medium / none). We render high-confidence (authoritative County GIS)
// segments as solid lines and lower-confidence (OSM/inferred) segments dashed,
// so the map carries the same provenance signal the legend documents.

export function addSidewalkLayer(map: maplibregl.Map): void {
  map.addSource('sidewalks', {
    type: 'vector',
    url: 'pmtiles:///data/westchester-sidewalks-v6.pmtiles',
    attribution:
      'Westchester County GIS (authoritative sidewalks) · OpenStreetMap · sidewalk coverage analysis v6',
  });

  map.addLayer(
    {
      id: 'sidewalks-line',
      type: 'line',
      source: 'sidewalks',
      'source-layer': 'sidewalks',
      paint: {
        'line-color': [
          'match',
          ['get', 'coverage_type'],
          'none', COLOR_NO,
          'one_side', COLOR_ONE,
          'both_sides', COLOR_BOTH,
          COLOR_UNKNOWN,
        ],
        'line-width': [
          'interpolate',
          ['linear'],
          ['zoom'],
          9, 0.5,
          12, 1.5,
          16, 3.0,
        ],
        'line-opacity': 0.9,
        // Solid for high-confidence (authoritative) data, dashed for
        // medium/none (OSM/inferred). MapLibre needs a numeric default branch.
        'line-dasharray': [
          'case',
          ['==', ['get', 'confidence'], 'high'], ['literal', [1, 0]],
          ['literal', [2, 1]],
        ],
      },
    },
    'road-label', // insert beneath road labels so street names stay on top (DVRPC convention)
  );
}
