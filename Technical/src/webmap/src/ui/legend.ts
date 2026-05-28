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
}

export { COLORS, LABELS };
