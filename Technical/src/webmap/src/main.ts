import type maplibregl from 'maplibre-gl';
import { initMap } from './map';
import { addSidewalkLayer } from './layers/sidewalks';
import { initSidebar } from './ui/sidebar';
import { initLegend } from './ui/legend';
import './styles/main.css';

const map = initMap('map');

map.on('load', () => {
  addSidewalkLayer(map);
  initSidebar(map);
  initLegend();
});

// Expose the map instance in dev and test builds so Playwright can introspect
// layer/source state without scraping the canvas. Never exposed in prod builds.
if (import.meta.env.DEV || import.meta.env.MODE === 'test') {
  (window as unknown as { __map: maplibregl.Map }).__map = map;
}
