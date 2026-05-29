import type maplibregl from 'maplibre-gl';
import { store, type ChoroplethKey, type DestinationKey } from '../state/store';
import { setDemographicVariable, DEMOGRAPHIC_VARS } from '../layers/overlays';
import { setOverlayLegend } from './legend';

// Overlay control panel (Task 3.E1).
//
// Three groups:
//   1. Choropleth picker — radio-style, ONE at a time (None / Demographics /
//      SVI / CEJST disadvantaged / HUD LMI). A sub-<select> for the 8
//      demographic variables appears only when Demographics is active.
//   2. Destinations — independent checkboxes (Schools / Metro-North / Parks).
//   3. Safety — independent checkbox (Pedestrian crashes; data limited).
//
// Choropleth → layer mapping. 'none' shows no fill.
const CHOROPLETH_LAYER: Record<Exclude<ChoroplethKey, 'none'>, string> = {
  demographics: 'ov-demographics',
  svi: 'ov-svi',
  cejst: 'ov-cejst',
  hudlmi: 'ov-hudlmi',
  priority: 'ov-bivariate',
};

const CHOROPLETH_OPTIONS: Array<{ key: ChoroplethKey; label: string }> = [
  { key: 'none', label: 'None' },
  { key: 'demographics', label: 'Demographics' },
  { key: 'svi', label: 'Social Vulnerability (SVI)' },
  { key: 'cejst', label: 'CEJST disadvantaged' },
  { key: 'hudlmi', label: 'HUD low/mod income' },
  { key: 'priority', label: 'Priority (gap × disadvantage)' },
];

const DEST_LAYER: Record<DestinationKey, string> = {
  schools: 'ov-schools',
  metronorth: 'ov-metronorth',
  parks: 'ov-parks',
};
const DEST_LABELS: Record<DestinationKey, string> = {
  schools: 'Schools',
  metronorth: 'Metro-North',
  parks: 'Parks',
};

const ALL_CHOROPLETH_LAYERS = Object.values(CHOROPLETH_LAYER);

export function initOverlaysPanel(map: maplibregl.Map): void {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;

  const demoOptions = Object.entries(DEMOGRAPHIC_VARS)
    .map(([v, meta]) => `<option value="${v}">${meta.label}</option>`)
    .join('');

  const panel = document.createElement('div');
  panel.id = 'overlays-panel';
  panel.innerHTML = `
    <h4 class="panel-title">Overlays</h4>
    <fieldset class="overlay-group">
      <legend class="overlay-group-title">Choropleth</legend>
      <ul class="overlay-list" role="list">
        ${CHOROPLETH_OPTIONS.map((o) => `
          <li>
            <label>
              <input type="radio" name="choropleth" data-choropleth="${o.key}" ${o.key === 'none' ? 'checked' : ''} />
              <span>${o.label}</span>
            </label>
          </li>
        `).join('')}
      </ul>
      <label class="filter-label" id="demographic-var-wrap" hidden>
        Variable
        <select id="demographic-var">${demoOptions}</select>
      </label>
      <label class="filter-label" id="overlay-opacity-wrap" hidden>
        Fill opacity
        <input
          type="range"
          id="overlay-opacity"
          min="0.2"
          max="0.9"
          step="0.05"
          value="0.7"
          aria-label="Choropleth fill opacity"
        />
      </label>
    </fieldset>
    <fieldset class="overlay-group">
      <legend class="overlay-group-title">Destinations</legend>
      <ul class="overlay-list" role="list">
        ${(Object.keys(DEST_LAYER) as DestinationKey[]).map((k) => `
          <li>
            <label>
              <input type="checkbox" data-destination="${k}" />
              <span>${DEST_LABELS[k]}</span>
            </label>
          </li>
        `).join('')}
      </ul>
    </fieldset>
    <fieldset class="overlay-group">
      <legend class="overlay-group-title">Safety</legend>
      <ul class="overlay-list" role="list">
        <li>
          <label>
            <input type="checkbox" data-crashes />
            <span>Pedestrian crashes</span>
          </label>
        </li>
      </ul>
      <p class="overlay-note">Fatal crashes; data limited.</p>
    </fieldset>
  `;

  // Mount after #filters-panel if present, else after #layer-toggles.
  const anchor =
    document.getElementById('filters-panel') ?? document.getElementById('layer-toggles');
  if (anchor && anchor.nextSibling) {
    sidebar.insertBefore(panel, anchor.nextSibling);
  } else if (anchor) {
    sidebar.appendChild(panel);
  } else {
    sidebar.prepend(panel);
  }

  // --- Wire DOM → store ----------------------------------------------------
  panel.querySelectorAll<HTMLInputElement>('input[data-choropleth]').forEach((rb) => {
    rb.addEventListener('change', () => {
      if (rb.checked) store.setChoropleth(rb.dataset.choropleth as ChoroplethKey);
    });
  });
  const varSelect = panel.querySelector<HTMLSelectElement>('#demographic-var');
  varSelect?.addEventListener('change', () => {
    store.setDemographicVar(varSelect.value);
  });
  panel.querySelectorAll<HTMLInputElement>('input[data-destination]').forEach((cb) => {
    cb.addEventListener('change', () => {
      store.setDestination(cb.dataset.destination as DestinationKey, cb.checked);
    });
  });
  const crashCb = panel.querySelector<HTMLInputElement>('input[data-crashes]');
  crashCb?.addEventListener('change', () => {
    store.setCrashes(crashCb.checked);
  });
  const opacitySlider = panel.querySelector<HTMLInputElement>('#overlay-opacity');
  opacitySlider?.addEventListener('input', () => {
    store.setOpacity(Number(opacitySlider.value));
  });

  const varWrap = panel.querySelector<HTMLLabelElement>('#demographic-var-wrap');
  const opacityWrap = panel.querySelector<HTMLLabelElement>('#overlay-opacity-wrap');

  // --- Apply store → map + DOM + legend -----------------------------------
  const apply = (): void => {
    const ov = store.get().overlays;

    // Choropleth: exactly one visible (or none).
    const activeLayer = ov.choropleth === 'none' ? null : CHOROPLETH_LAYER[ov.choropleth];
    ALL_CHOROPLETH_LAYERS.forEach((id) => {
      if (map.getLayer(id)) {
        map.setLayoutProperty(id, 'visibility', id === activeLayer ? 'visible' : 'none');
      }
    });
    if (ov.choropleth === 'demographics') setDemographicVariable(map, ov.demographicVar);

    // Opacity slider applies to the active GRADIENT/bivariate fill. CEJST is a
    // single categorical tint with its own baked alpha, so it's exempt.
    if (activeLayer && map.getLayer(activeLayer) && ov.choropleth !== 'cejst') {
      map.setPaintProperty(activeLayer, 'fill-opacity', ov.opacity);
    }

    // Destinations + crashes (independent).
    (Object.keys(DEST_LAYER) as DestinationKey[]).forEach((k) => {
      const id = DEST_LAYER[k];
      if (map.getLayer(id)) {
        map.setLayoutProperty(id, 'visibility', ov.destinations[k] ? 'visible' : 'none');
      }
    });
    if (map.getLayer('ov-crashes')) {
      map.setLayoutProperty('ov-crashes', 'visibility', ov.crashes ? 'visible' : 'none');
    }

    // DOM reflection.
    if (varWrap) varWrap.hidden = ov.choropleth !== 'demographics';
    // Opacity slider is relevant for any gradient/bivariate fill (not None, not
    // the categorical CEJST tint).
    if (opacityWrap) {
      opacityWrap.hidden = ov.choropleth === 'none' || ov.choropleth === 'cejst';
    }
    if (opacitySlider && Number(opacitySlider.value) !== ov.opacity) {
      opacitySlider.value = String(ov.opacity);
    }
    panel.querySelectorAll<HTMLInputElement>('input[data-choropleth]').forEach((rb) => {
      rb.checked = rb.dataset.choropleth === ov.choropleth;
    });
    if (varSelect && varSelect.value !== ov.demographicVar) varSelect.value = ov.demographicVar;
    panel.querySelectorAll<HTMLInputElement>('input[data-destination]').forEach((cb) => {
      cb.checked = ov.destinations[cb.dataset.destination as DestinationKey];
    });
    if (crashCb) crashCb.checked = ov.crashes;

    // Legend.
    const points: string[] = [];
    (Object.keys(ov.destinations) as DestinationKey[]).forEach((k) => {
      if (ov.destinations[k]) points.push(k);
    });
    if (ov.crashes) points.push('crashes');
    setOverlayLegend({
      ...legendOptsFor(ov.choropleth, ov.demographicVar),
      points,
    });
  };
  store.subscribe(apply);
  apply();
}

// Build the gradient title + min/max labels for the active choropleth.
function legendOptsFor(choropleth: ChoroplethKey, demographicVar: string): {
  choropleth: ChoroplethKey;
  title?: string;
  minLabel?: string;
  maxLabel?: string;
  gradient?: 'blue' | 'income';
} {
  switch (choropleth) {
    case 'demographics': {
      const meta = DEMOGRAPHIC_VARS[demographicVar] ?? DEMOGRAPHIC_VARS.pct_poverty;
      if (meta.kind === 'income') {
        return {
          choropleth,
          title: meta.label,
          gradient: 'income',
          minLabel: '$30k',
          maxLabel: '$250k',
        };
      }
      return { choropleth, title: meta.label, gradient: 'blue', minLabel: '0%', maxLabel: '100%' };
    }
    case 'svi':
      return { choropleth, title: 'Social Vulnerability', gradient: 'blue', minLabel: 'Low', maxLabel: 'High' };
    case 'hudlmi':
      return { choropleth, title: 'HUD low/mod income', gradient: 'blue', minLabel: '0%', maxLabel: '100%' };
    case 'cejst':
      return { choropleth, title: 'CEJST disadvantaged' };
    case 'priority':
      return { choropleth, title: 'Priority (gap × disadvantage)' };
    default:
      return { choropleth: 'none' };
  }
}
