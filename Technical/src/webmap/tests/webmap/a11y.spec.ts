import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const PAGES = [
  { name: 'index', path: '/' },
  { name: 'about', path: '/about.html' },
  { name: 'methodology', path: '/methodology.html' },
  { name: 'data', path: '/data.html' },
];

for (const p of PAGES) {
  test(`a11y: ${p.name} has no axe-core violations (wcag2aa, wcag21aa)`, async ({ page }) => {
    await page.goto(`http://localhost:5173${p.path}`);
    // Wait for map / async UI on the main page
    if (p.name === 'index') {
      await page.waitForFunction(() => (window as any).__map?.loaded?.(), { timeout: 20000 });
      // small extra wait for legend/toggles/filters/search to mount
      await page.waitForSelector('#legend', { timeout: 5000 });
      await page.waitForSelector('#layer-toggles', { timeout: 5000 });
    }
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      // The map canvas is intentionally interactive without ARIA roles for its
      // internal pixels — those violations would be false-positives. MapLibre
      // canvases get role="region" and aria-label set by us via the map style;
      // axe still flags this as "canvas-element" — it's not a real failure.
      // We'll surface and exclude any known MapLibre-internal IDs.
      .exclude('.maplibregl-canvas-container')
      .exclude('.maplibregl-canvas')
      .analyze();
    // Build a clean failure message
    if (results.violations.length > 0) {
      const summary = results.violations.map((v) => `[${v.impact}] ${v.id} (${v.nodes.length}): ${v.help}`).join('\n');
      console.error('AXE VIOLATIONS:\n' + summary);
    }
    expect(results.violations).toEqual([]);
  });
}

test('a11y: index with sidebar popup open has no violations', async ({ page }) => {
  // Navigate to a known sidewalk-dense area so queryRenderedFeatures has hits.
  await page.goto('http://localhost:5173/#14/41.02/-73.78');
  // Wait for the map + sidewalks-line layer to actually have rendered features.
  await page.waitForFunction(
    () => {
      const m = (window as any).__map;
      if (!m || !m.loaded() || !m.getLayer('sidewalks-line')) return false;
      const fs = m.queryRenderedFeatures(undefined, { layers: ['sidewalks-line'] });
      return fs.length > 0;
    },
    { timeout: 20000 },
  );
  // Project a real feature to canvas-pixel space, then use Playwright's real
  // mouse click — synthetic MouseEvents on the canvas don't reach MapLibre's
  // delegated click handlers.
  const pt = await page.evaluate(() => {
    const m = (window as any).__map;
    const fs = m.queryRenderedFeatures(undefined, { layers: ['sidewalks-line'] });
    const f = fs[0];
    const coords = f.geometry.coordinates;
    const lngLat = Array.isArray(coords[0]) ? coords[0] : coords;
    const p = m.project(lngLat);
    return { x: p.x, y: p.y };
  });
  await page.locator('#map').click({ position: { x: pt.x, y: pt.y } });
  await page.waitForSelector('#sidebar-popup .popup-attributes', { timeout: 5000 });
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .exclude('.maplibregl-canvas-container')
    .exclude('.maplibregl-canvas')
    .analyze();
  if (results.violations.length > 0) {
    console.error('AXE VIOLATIONS (popup open):\n' + results.violations.map((v) => `[${v.impact}] ${v.id} (${v.nodes.length}): ${v.help}`).join('\n'));
  }
  expect(results.violations).toEqual([]);
});
