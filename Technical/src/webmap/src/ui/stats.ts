interface StatsByClass { segments: number; segments_pct: number; miles: number; miles_pct: number; }
interface Muni { name: string; segments: number; miles: number; pct_any_coverage: number; by_class: Record<string, { segments: number; miles: number }>; }
interface Stats {
  as_of: string;
  version: string;
  totals: { segments: number; miles: number; pct_any_coverage: number };
  by_class: Record<'none' | 'one_side' | 'both_sides', StatsByClass>;
  by_municipality: Muni[];
}

// gap_rates.json — only the summary headlines are consumed here.
interface GapSummary { overall_gap_rate: number; }
interface GapType { summary: { quarter_mile: GapSummary; half_mile: GapSummary }; }
interface GapRates { by_type: { schools?: GapType; metronorth?: GapType } }

// analysis_summary.json — connectivity headline + Theil disparity.
interface AnalysisSummary {
  connectivity?: { n_islands: number; largest_island_pct: number; total_sidewalk_miles: number };
  disparity?: { value: number; n_municipalities: number; explainer: string };
}

async function fetchJson<T>(url: string): Promise<T | null> {
  try {
    const res = await fetch(url);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

const COVERAGE_LABELS: Record<string, string> = {
  none: 'No sidewalk',
  one_side: 'One side',
  both_sides: 'Both sides',
};

export async function initStatsPanel(): Promise<void> {
  // Stats panel mounts BELOW the map (#app is a grid). Insert a new region as a sibling.
  // We add it after #app inside <body>, full-width.
  const body = document.body;
  if (!body || document.getElementById('stats-panel')) return;

  const stats = await fetchJson<Stats>('/data/stats.json');
  if (!stats) return; // graceful degrade — panel just doesn't appear
  // Gap-rate + analysis headlines are best-effort; the panel still renders if
  // these are missing.
  const [gap, analysis] = await Promise.all([
    fetchJson<GapRates>('/data/gap_rates.json'),
    fetchJson<AnalysisSummary>('/data/analysis_summary.json'),
  ]);

  const panel = document.createElement('section');
  panel.id = 'stats-panel';
  panel.setAttribute('aria-label', 'Summary statistics');

  const num = (n: number) => n.toLocaleString('en-US');
  const pct = (n: number) => `${n.toFixed(1)}%`;
  const pct0 = (frac: number) => `${(frac * 100).toFixed(1)}%`;

  // Per-municipality coverage bar chart (ALL municipalities, worst -> best).
  const muniSorted = [...stats.by_municipality].sort(
    (a, b) => a.pct_any_coverage - b.pct_any_coverage,
  );
  const muniChart = `
    <h4 id="muni-chart-title">Coverage by municipality</h4>
    <div
      class="muni-chart"
      role="img"
      aria-labelledby="muni-chart-title"
      aria-describedby="muni-chart-desc"
    >
      ${muniSorted.map((m) => `
        <div class="muni-bar-row">
          <span class="muni-bar-name">${escapeHtml(m.name)}</span>
          <span class="muni-bar-track" role="presentation">
            <span class="muni-bar-fill" style="width: ${m.pct_any_coverage.toFixed(1)}%"></span>
          </span>
          <span class="muni-bar-val">${pct(m.pct_any_coverage)}</span>
        </div>`).join('')}
    </div>
    <p id="muni-chart-desc" class="visually-hidden">
      Horizontal bar chart of ${muniSorted.length} municipalities sorted from
      lowest to highest percent of road-miles with sidewalk on at least one
      side. Lowest: ${escapeHtml(muniSorted[0]?.name ?? '')}
      at ${pct(muniSorted[0]?.pct_any_coverage ?? 0)}. Highest:
      ${escapeHtml(muniSorted[muniSorted.length - 1]?.name ?? '')}
      at ${pct(muniSorted[muniSorted.length - 1]?.pct_any_coverage ?? 0)}.
    </p>
    <table class="stats-table visually-hidden">
      <caption>Coverage by municipality (table fallback)</caption>
      <thead><tr><th>Municipality</th><th>&ge;1 side</th></tr></thead>
      <tbody>
        ${muniSorted.map((m) => `
          <tr><td>${escapeHtml(m.name)}</td><td>${pct(m.pct_any_coverage)}</td></tr>`).join('')}
      </tbody>
    </table>`;

  // Walkability-gap callouts (school / Metro-North gap rates + connectivity).
  const callouts: string[] = [];
  const schoolQ = gap?.by_type?.schools?.summary?.quarter_mile?.overall_gap_rate;
  const schoolH = gap?.by_type?.schools?.summary?.half_mile?.overall_gap_rate;
  if (typeof schoolQ === 'number') {
    callouts.push(
      `<strong>${pct0(schoolQ)}</strong> of road-feet within &frac14; mile of schools lack sidewalks`
      + (typeof schoolH === 'number' ? ` (<strong>${pct0(schoolH)}</strong> within &frac12; mile).` : '.'),
    );
  }
  const mnQ = gap?.by_type?.metronorth?.summary?.quarter_mile?.overall_gap_rate;
  const mnH = gap?.by_type?.metronorth?.summary?.half_mile?.overall_gap_rate;
  if (typeof mnQ === 'number') {
    callouts.push(
      `<strong>${pct0(mnQ)}</strong> of road-feet within &frac14; mile of Metro-North stations lack sidewalks`
      + (typeof mnH === 'number' ? ` (<strong>${pct0(mnH)}</strong> within &frac12; mile).` : '.'),
    );
  }
  const conn = analysis?.connectivity;
  if (conn) {
    callouts.push(
      `Sidewalks form <strong>${num(conn.n_islands)}</strong> disconnected networks; `
      + `the largest covers only <strong>${conn.largest_island_pct.toFixed(0)}%</strong> `
      + `of all ${num(Math.round(conn.total_sidewalk_miles))} sidewalk miles.`,
    );
  }
  const gapSection = callouts.length
    ? `<h4>Walkability gaps</h4>
       <ul class="stats-callouts" role="list">
         ${callouts.map((c) => `<li>${c}</li>`).join('')}
       </ul>`
    : '';

  // Theil disparity (between-municipality inequality of coverage).
  const disp = analysis?.disparity;
  const dispSection = disp
    ? `<h4>Disparity</h4>
       <p class="stats-disparity">
         Theil index: <strong>${disp.value.toFixed(3)}</strong>
         <span class="overlay-note">${escapeHtml(disp.explainer)}</span>
       </p>`
    : '';

  panel.innerHTML = `
    <div class="stats-header">
      <h3 class="stats-title">County summary <small>(v${escapeHtml(stats.version.replace(/^v/, ''))}, ${escapeHtml(stats.as_of)})</small></h3>
      <button class="stats-toggle" type="button" aria-expanded="false" aria-controls="stats-body">Show breakdown</button>
    </div>
    <ul class="stats-headline" role="list">
      <li><span class="stats-num">${num(stats.totals.segments)}</span><span class="stats-label">segments</span></li>
      <li><span class="stats-num">${num(Math.round(stats.totals.miles))}</span><span class="stats-label">miles</span></li>
      <li><span class="stats-num">${pct(stats.totals.pct_any_coverage)}</span><span class="stats-label">have sidewalk on &ge;1 side</span></li>
    </ul>
    <div class="stats-body" id="stats-body" hidden>
      <h4>Coverage breakdown</h4>
      <ul class="stats-bars" role="list">
        ${(['none', 'one_side', 'both_sides'] as const).map((k) => {
          const r = stats!.by_class[k];
          return `
            <li>
              <div class="stats-bar-label">
                <span class="swatch swatch-${k}" aria-hidden="true"></span>
                <span>${COVERAGE_LABELS[k]}</span>
                <span class="stats-bar-pct">${pct(r.miles_pct)}</span>
              </div>
              <div class="stats-bar" role="presentation">
                <div class="stats-bar-fill stats-bar-fill-${k}" style="width: ${r.miles_pct.toFixed(1)}%"></div>
              </div>
              <div class="stats-bar-detail">${num(Math.round(r.miles))} mi &middot; ${num(r.segments)} segments</div>
            </li>
          `;
        }).join('')}
      </ul>
      ${gapSection}
      ${dispSection}
      ${muniChart}
    </div>
  `;

  body.appendChild(panel);
  const toggle = panel.querySelector<HTMLButtonElement>('.stats-toggle')!;
  const innerBody = panel.querySelector<HTMLDivElement>('#stats-body')!;
  toggle.addEventListener('click', () => {
    const expanded = toggle.getAttribute('aria-expanded') === 'true';
    toggle.setAttribute('aria-expanded', String(!expanded));
    toggle.textContent = expanded ? 'Show breakdown' : 'Hide breakdown';
    innerBody.hidden = expanded;
  });
}

function escapeHtml(s: string): string {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));
}
