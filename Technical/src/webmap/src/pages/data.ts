interface Manifest {
  as_of: string;
  version: string;
  feature_count: number;
  license: string;
  files: { name: string; format: string; size_bytes: number }[];
  attribute_schema: Record<string, string>;
}

function fmtSize(n: number): string {
  if (n > 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  if (n > 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${n} B`;
}

function escapeHtml(s: string): string {
  return String(s).replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!),
  );
}

async function main(): Promise<void> {
  const tbody = document.getElementById('downloads-tbody')!;
  const schemaDl = document.getElementById('schema-dl')!;
  const citation = document.getElementById('citation')!;
  try {
    const res = await fetch('/data/downloads/manifest.json');
    if (!res.ok) throw new Error(`manifest.json ${res.status}`);
    const m = (await res.json()) as Manifest;
    tbody.innerHTML = m.files
      .map(
        (f) => `
      <tr>
        <td><a href="/data/downloads/${escapeHtml(f.name)}">${escapeHtml(f.name)}</a></td>
        <td>${escapeHtml(f.format)}</td>
        <td>${fmtSize(f.size_bytes)}</td>
      </tr>
    `,
      )
      .join('');
    schemaDl.innerHTML = Object.entries(m.attribute_schema)
      .map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd>`)
      .join('');
    citation.textContent = `Westchester Sidewalk Coverage ${m.version} (${m.as_of}).\n${m.feature_count.toLocaleString('en-US')} features. License: ${m.license}.`;
  } catch {
    tbody.innerHTML = `<tr><td colspan="3"><em>Failed to load manifest. Run \`python Technical/src/etl/build_downloads.py\` to generate downloads.</em></td></tr>`;
    schemaDl.innerHTML = '<dt><em>Unavailable</em></dt>';
    citation.textContent = '(manifest not available)';
  }
}

main();
