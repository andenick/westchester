import { test, expect } from '@playwright/test';

test('municipalities layer loads, has ~48 features, renders below sidewalks', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });

  // Centre on Yonkers / central Westchester at z12 (inside the label minzoom of 11).
  await page.goto('/#12/41.02/-73.78');
  const canvas = page.locator('#map canvas.maplibregl-canvas');
  await expect(canvas).toBeVisible({ timeout: 10000 });

  // Wait for the map's load event and all three muni layers to register.
  // We don't poke the source's internal `_data` (MapLibre stores the URL there
  // when `data:` is a string) — instead we fetch the GeoJSON file directly and
  // query rendered features once the layer is on-screen.
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: {
          loaded: () => boolean;
          getLayer: (id: string) => unknown;
        };
      }).__map;
      return !!(
        m && m.loaded() &&
        m.getLayer('municipalities-fill') &&
        m.getLayer('municipalities-line') &&
        m.getLayer('municipalities-label')
      );
    },
    null,
    { timeout: 15000 },
  );

  // Feature count comes from the underlying GeoJSON (authoritative count for
  // the full municipality set, not just what's visible in the viewport).
  const featureCount = await page.evaluate(async () => {
    const resp = await fetch('/data/municipalities.geojson');
    const fc = await resp.json();
    return Array.isArray(fc.features) ? fc.features.length : 0;
  });

  const types = await page.evaluate(async () => {
    const resp = await fetch('/data/municipalities.geojson');
    const fc = await resp.json();
    return (fc.features as { properties: { type: string } }[]).map((f) => f.properties.type);
  });

  const layerOrder = await page.evaluate(() => {
    const m = (window as unknown as { __map: { getStyle: () => { layers: { id: string }[] } } }).__map;
    const ids = m.getStyle().layers.map((l) => l.id);
    return {
      muniLineIdx: ids.indexOf('municipalities-line'),
      muniLabelIdx: ids.indexOf('municipalities-label'),
      sidewalksIdx: ids.indexOf('sidewalks-line'),
    };
  });

  const info = { featureCount, types, ...layerOrder };

  // Westchester has 6 cities + 19 towns + 23 villages = 48 munis. Allow a
  // small tolerance for source-schema drift.
  expect(info.featureCount).toBeGreaterThanOrEqual(40);
  expect(info.featureCount).toBeLessThanOrEqual(60);

  // Sidewalk line must render above the municipality polygons / outlines so
  // the colour-coded coverage layer is never occluded by the context geography.
  expect(info.muniLineIdx).toBeGreaterThanOrEqual(0);
  expect(info.sidewalksIdx).toBeGreaterThan(info.muniLineIdx);

  // Sanity: at least one feature of each muni type was loaded.
  const typeSet = new Set(info.types);
  expect(typeSet.has('city')).toBe(true);
  expect(typeSet.has('town')).toBe(true);
  expect(typeSet.has('village')).toBe(true);

  await page.waitForTimeout(1500);
  const fatal = consoleErrors.filter((e) => /Uncaught|TypeError|ReferenceError/i.test(e));
  expect(fatal, `Console errors: ${fatal.join('\n')}`).toHaveLength(0);
});
