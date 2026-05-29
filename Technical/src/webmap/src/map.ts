import maplibregl from 'maplibre-gl';
import { Protocol } from 'pmtiles';
import 'maplibre-gl/dist/maplibre-gl.css';
import basemapStyle from './styles/basemap-light.json';

export function initMap(container: string): maplibregl.Map {
  const protocol = new Protocol();
  maplibregl.addProtocol('pmtiles', protocol.tile);

  const map = new maplibregl.Map({
    container,
    style: basemapStyle as maplibregl.StyleSpecification,
    center: [-73.78, 41.05],
    zoom: 10,
    hash: true,
    maxBounds: [[-74.1, 40.85], [-73.3, 41.45]],
  });

  map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), 'top-left');
  map.addControl(new maplibregl.ScaleControl({ unit: 'imperial' }), 'bottom-right');
  map.addControl(new maplibregl.AttributionControl({ compact: false }), 'bottom-right');

  return map;
}
