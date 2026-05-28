import { test, expect } from '@playwright/test';

test('sidewalk vector layer loads and is inserted beneath road-label', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });

  // Center on Yonkers / central Westchester at z14 — well inside PMTiles bounds.
  await page.goto('/#14/41.02/-73.78');
  const canvas = page.locator('#map canvas.maplibregl-canvas');
  await expect(canvas).toBeVisible({ timeout: 10000 });

  // Wait for the map to fire 'load' and the layer-adding callback to run, plus
  // a tile fetch round-trip from the dev server.
  await page.waitForFunction(
    () => {
      const m = (window as unknown as { __map?: { getLayer?: (id: string) => unknown } }).__map;
      return !!(m && m.getLayer && m.getLayer('sidewalks-line'));
    },
    null,
    { timeout: 15000 },
  );

  // The layer must exist and reference the right source + source-layer.
  const layerInfo = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: {
        getLayer: (id: string) => { source: string; sourceLayer: string; type: string } | undefined;
        getSource: (id: string) => unknown;
        getStyle: () => { layers: { id: string }[] };
      };
    }).__map;
    const layer = m.getLayer('sidewalks-line');
    const source = m.getSource('sidewalks');
    const ids = m.getStyle().layers.map((l) => l.id);
    return {
      hasLayer: !!layer,
      type: layer?.type,
      sourceLayer: layer?.sourceLayer,
      hasSource: !!source,
      sidewalkIdx: ids.indexOf('sidewalks-line'),
      labelIdx: ids.indexOf('road-label'),
    };
  });

  expect(layerInfo.hasLayer).toBe(true);
  expect(layerInfo.hasSource).toBe(true);
  expect(layerInfo.type).toBe('line');
  expect(layerInfo.sourceLayer).toBe('sidewalks');
  // sidewalks-line must be beneath road-label so street names stay on top.
  expect(layerInfo.sidewalkIdx).toBeGreaterThanOrEqual(0);
  expect(layerInfo.labelIdx).toBeGreaterThan(layerInfo.sidewalkIdx);

  // Allow tile/render to settle, then ensure no fatal JS errors fired.
  await page.waitForTimeout(2000);
  const fatal = consoleErrors.filter((e) => /Uncaught|TypeError|ReferenceError/i.test(e));
  expect(fatal, `Console errors: ${fatal.join('\n')}`).toHaveLength(0);
});
