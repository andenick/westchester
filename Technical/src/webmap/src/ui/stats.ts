interface StatsByClass { segments: number; segments_pct: number; miles: number; miles_pct: number; }
interface Muni { name: string; segments: number; miles: number; pct_any_coverage: number; by_class: Record<string, { segments: number; miles: number }>; }
interface Stats {
  as_of: string;
  version: string;
  totals: { segments: number; miles: number; pct_any_coverage: number };
  by_class: Record<'none' | 'one_side' | 'both_sides', StatsByClass>;
  by_municipality: Muni[];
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

  let stats: Stats | null = null;
  try {
    const res = await fetch('/data/stats.json');
    if (!res.ok) return;
    stats = await res.json();
  } catch {
    return; // graceful degrade — panel just doesn't appear
  }
  if (!stats) return;

  const panel = document.createElement('section');
  panel.id = 'stats-panel';
  panel.setAttribute('aria-label', 'Summary statistics');

  const num = (n: number) => n.toLocaleString('en-US');
  const pct = (n: number) => `${n.toFixed(1)}%`;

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
      <h4>Lowest-coverage municipalities</h4>
      <table class="stats-table">
        <thead><tr><th>Municipality</th><th>Miles</th><th>&ge;1 side</th></tr></thead>
        <tbody>
          ${stats.by_municipality.slice(0, 10).map((m) => `
            <tr>
              <td>${escapeHtml(m.name)}</td>
              <td>${num(Math.round(m.miles))}</td>
              <td>${pct(m.pct_any_coverage)}</td>
            </tr>`).join('')}
        </tbody>
      </table>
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
