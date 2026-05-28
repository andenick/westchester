import type maplibregl from 'maplibre-gl';
import { store, type LayerKey } from '../state/store';

// Map logical layer keys to the MapLibre layer IDs they control.
// Toggling 'municipalities' affects the fill, line, AND label sublayers.
const LAYER_GROUPS: Record<LayerKey, string[]> = {
  sidewalks: ['sidewalks-line'],
  municipalities: ['municipalities-fill', 'municipalities-line', 'municipalities-label'],
};

const LABELS: Record<LayerKey, string> = {
  sidewalks: 'Sidewalk coverage',
  municipalities: 'Municipal boundaries',
};

export function initLayerToggles(map: maplibregl.Map): void {
  // Insert the panel into #sidebar, above the click-popup container.
  // We prepend so popup attributes (added by sidebar.ts) appear below the toggles.
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;

  const panel = document.createElement('div');
  panel.id = 'layer-toggles';
  panel.innerHTML = `
    <h4 class="panel-title">Layers</h4>
    <ul class="layer-list" role="list">
      ${(['sidewalks', 'municipalities'] as LayerKey[]).map((k) => `
        <li>
          <label>
            <input type="checkbox" data-layer-key="${k}" ${store.get().layers[k] ? 'checked' : ''} />
            <span>${LABELS[k]}</span>
          </label>
        </li>
      `).join('')}
    </ul>
  `;
  sidebar.prepend(panel);

  // Wire checkboxes to the store.
  panel.querySelectorAll<HTMLInputElement>('input[data-layer-key]').forEach((cb) => {
    cb.addEventListener('change', () => {
      const key = cb.dataset.layerKey as LayerKey;
      store.setLayer(key, cb.checked);
    });
  });

  // Apply state to the map whenever it changes (and once initially).
  const apply = (): void => {
    const { layers } = store.get();
    (Object.keys(LAYER_GROUPS) as LayerKey[]).forEach((key) => {
      const vis = layers[key] ? 'visible' : 'none';
      LAYER_GROUPS[key].forEach((id) => {
        if (map.getLayer(id)) {
          map.setLayoutProperty(id, 'visibility', vis);
        }
      });
    });
  };
  store.subscribe(apply);
  apply();
}
