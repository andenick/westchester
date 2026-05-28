// Friendly human-readable labels for the three coverage_type enum values
// emitted by the analyzer pipeline. Verified in Task 1.3 against PMTiles
// tilestats: {"both_sides", "none", "one_side"}.
const COVERAGE_LABELS: Record<string, string> = {
  none: 'No sidewalk',
  one_side: 'One side',
  both_sides: 'Both sides',
};

// HTML-escape vector-tile property values before injecting into innerHTML.
// Our analyzer controls these, but defense-in-depth is cheap: any future
// data source (OSM-derived, third-party joins) could carry hostile strings.
function escapeHtml(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!),
  );
}

function pct(n: unknown): string {
  return n == null ? '—' : `${Math.round(Number(n))}%`;
}

function lenFt(n: unknown): string {
  return n == null ? '—' : `${Math.round(Number(n))} ft`;
}

export function renderPopup(props: Record<string, unknown>): string {
  const rawCoverage = props.coverage_type;
  const coverage =
    (typeof rawCoverage === 'string' && COVERAGE_LABELS[rawCoverage]) ||
    rawCoverage ||
    'unknown';
  const source = props.source_tier ?? 'buffer_inferred';

  return `
    <div class="popup-attributes">
      <h3>Segment ${escapeHtml(props.road_id ?? '')}</h3>
      <dl>
        <dt>Coverage</dt><dd>${escapeHtml(coverage)}</dd>
        <dt>Left side</dt><dd>${pct(props.left_pct)}</dd>
        <dt>Right side</dt><dd>${pct(props.right_pct)}</dd>
        <dt>Segment length</dt><dd>${lenFt(props.road_length_ft)}</dd>
        <dt>Source</dt><dd>${escapeHtml(source)}</dd>
      </dl>
      <button class="close-btn" type="button" aria-label="Close" onclick="(function(){const c=document.getElementById('sidebar-popup');if(c)c.innerHTML='';document.getElementById('sidebar')?.classList.remove('open');})()">Close</button>
    </div>
  `;
}
