const COLORS = {
  none: '#D55E00',
  one_side: '#E69F00',
  both_sides: '#009E73',
} as const;

const LABELS = {
  none: 'No sidewalk',
  one_side: 'One side',
  both_sides: 'Both sides',
} as const;

export function initLegend(): void {
  const root = document.getElementById('legend');
  if (!root) return;

  root.innerHTML = `
    <div class="legend-header">
      <span class="legend-title">Sidewalk coverage</span>
      <button class="legend-toggle" type="button" aria-label="Collapse legend" aria-expanded="true">−</button>
    </div>
    <ul class="legend-items" role="list">
      <li><span class="swatch swatch-none" aria-hidden="true"></span><span>${LABELS.none}</span></li>
      <li><span class="swatch swatch-one_side" aria-hidden="true"></span><span>${LABELS.one_side}</span></li>
      <li><span class="swatch swatch-both_sides" aria-hidden="true"></span><span>${LABELS.both_sides}</span></li>
    </ul>
    <p class="legend-note">Segments are colored by coverage.</p>
    <p class="legend-note legend-note-muted">Dashed line = lower-confidence (OSM/inferred) source.</p>
  `;

  const btn = root.querySelector<HTMLButtonElement>('.legend-toggle');
  const items = root.querySelector<HTMLUListElement>('.legend-items');
  btn?.addEventListener('click', () => {
    const expanded = btn.getAttribute('aria-expanded') === 'true';
    btn.setAttribute('aria-expanded', String(!expanded));
    btn.setAttribute('aria-label', expanded ? 'Expand legend' : 'Collapse legend');
    btn.textContent = expanded ? '+' : '−';
    if (items) items.style.display = expanded ? 'none' : '';
  });

  // Overlay legend region — appended once, populated by setOverlayLegend().
  if (!root.querySelector('#overlay-legend')) {
    const ov = document.createElement('div');
    ov.id = 'overlay-legend';
    ov.hidden = true;
    root.appendChild(ov);
  }
}

// --- Overlay legend (Task 3.E1) -------------------------------------------
// Renders a small gradient bar (sequential choropleths), a categorical swatch
// (CEJST), and point swatches for active destination / crash layers. Hidden
// when nothing overlay-related is active.

const BLUE_GRADIENT = 'linear-gradient(to right, #F7FBFF, #C6DBEF, #6BAED6, #3182BD, #08519C, #08306B)';
const INCOME_GRADIENT = 'linear-gradient(to right, #EDF8E9, #A1D99B, #41AB5D, #238B45, #00441B)';

const POINT_COLORS: Record<string, string> = {
  schools: '#0072B2',
  metronorth: '#CC79A7',
  parks: '#009E73',
  crashes: '#D55E00',
};
const POINT_LABELS: Record<string, string> = {
  schools: 'Schools',
  metronorth: 'Metro-North',
  parks: 'Parks',
  crashes: 'Pedestrian crashes',
};

// Bivariate priority 2x2 swatch colours — must mirror BIVARIATE_CELLS in
// src/layers/overlays.ts. Order is row-major: [well-covered, low-coverage] x
// [not-disadvantaged, disadvantaged].
const BIVARIATE_GRID = {
  lowGrey: '#E8E8E8',
  pink: '#C879A6',
  blue: '#82BAD0',
  priority: '#5A3A7A',
} as const;

export interface OverlayLegendOpts {
  choropleth: 'none' | 'demographics' | 'svi' | 'cejst' | 'hudlmi' | 'priority';
  // Title + min/max labels for the active gradient choropleth.
  title?: string;
  minLabel?: string;
  maxLabel?: string;
  gradient?: 'blue' | 'income';
  // Active point layers to show swatches for (subset of POINT_LABELS keys).
  points?: string[];
}

export function setOverlayLegend(opts: OverlayLegendOpts): void {
  const root = document.getElementById('overlay-legend');
  if (!root) return;

  const blocks: string[] = [];

  if (opts.choropleth === 'cejst') {
    blocks.push(`
      <div class="overlay-legend-block">
        <span class="overlay-legend-title">${opts.title ?? 'CEJST disadvantaged'}</span>
        <ul class="legend-items" role="list">
          <li><span class="swatch" style="background: rgba(107,45,92,0.55);"></span><span>Disadvantaged community</span></li>
        </ul>
      </div>
    `);
  } else if (opts.choropleth === 'priority') {
    // 2x2 bivariate matrix. Swatches are decorative (aria-hidden); the axis +
    // cell labels carry the meaning, plus a text caption for screen readers.
    blocks.push(`
      <div class="overlay-legend-block overlay-bivariate" id="overlay-bivariate-legend">
        <span class="overlay-legend-title">${opts.title ?? 'Priority (gap × disadvantage)'}</span>
        <div class="bivariate-grid" role="img" aria-label="Two-by-two matrix: darker = lower sidewalk coverage and more disadvantaged (higher priority)">
          <span class="bivariate-axis-y" aria-hidden="true">Sidewalk coverage</span>
          <div class="bivariate-cells" aria-hidden="true">
            <span class="bivariate-cell" style="background:${BIVARIATE_GRID.blue};" title="Low coverage, not disadvantaged"></span>
            <span class="bivariate-cell" style="background:${BIVARIATE_GRID.priority};" title="Low coverage + disadvantaged (priority)"></span>
            <span class="bivariate-cell" style="background:${BIVARIATE_GRID.lowGrey};" title="Well covered, not disadvantaged"></span>
            <span class="bivariate-cell" style="background:${BIVARIATE_GRID.pink};" title="Well covered, disadvantaged"></span>
          </div>
          <span class="bivariate-axis-x" aria-hidden="true">Disadvantaged (CEJST)</span>
        </div>
        <p class="overlay-note">Dark purple = low sidewalk coverage AND disadvantaged (highest priority).</p>
      </div>
    `);
  } else if (opts.choropleth !== 'none') {
    const grad = opts.gradient === 'income' ? INCOME_GRADIENT : BLUE_GRADIENT;
    blocks.push(`
      <div class="overlay-legend-block">
        <span class="overlay-legend-title">${opts.title ?? ''}</span>
        <div class="overlay-gradient" style="background: ${grad};" aria-hidden="true"></div>
        <div class="overlay-gradient-labels">
          <span>${opts.minLabel ?? 'Low'}</span>
          <span>${opts.maxLabel ?? 'High'}</span>
        </div>
      </div>
    `);
  }

  const points = opts.points ?? [];
  if (points.length > 0) {
    blocks.push(`
      <div class="overlay-legend-block">
        <span class="overlay-legend-title">Points</span>
        <ul class="legend-items" role="list">
          ${points.map((p) => `
            <li><span class="swatch swatch-dot" style="background:${POINT_COLORS[p] ?? '#666'};"></span><span>${POINT_LABELS[p] ?? p}</span></li>
          `).join('')}
        </ul>
      </div>
    `);
  }

  if (blocks.length === 0) {
    root.hidden = true;
    root.innerHTML = '';
    return;
  }
  root.hidden = false;
  root.innerHTML = blocks.join('');
}

export { COLORS, LABELS };
