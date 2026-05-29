import { test, expect } from '@playwright/test';

// Task 4.B — frontend gap analysis: connectivity-island + transit-walkshed
// overlays, per-municipality coverage chart, gap-rate callouts, walkshed click.

async function waitForAnalysis(page: import('@playwright/test').Page): Promise<void> {
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: { loaded: () => boolean; getLayer: (id: string) => unknown };
      }).__map;
      return !!(
        m &&
        m.loaded() &&
        m.getLayer('ov-islands') &&
        m.getLayer('ov-walksheds') &&
        document.getElementById('overlays-panel')
      );
    },
    { timeout: 20000 },
  );
}

function layout(page: import('@playwright/test').Page, id: string): Promise<unknown> {
  return page.evaluate(
    (layerId) =>
      (window as unknown as {
        __map: { getLayoutProperty: (id: string, n: string) => unknown };
      }).__map.getLayoutProperty(layerId, 'visibility'),
    id,
  );
}

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await waitForAnalysis(page);
});

test('toggling Sidewalk islands makes ov-islands visible', async ({ page }) => {
  expect(await layout(page, 'ov-islands')).toBe('none');
  await page.locator('#overlays-panel input[data-analysis="islands"]').check();
  expect(await layout(page, 'ov-islands')).toBe('visible');
});

test('Transit walksheds toggles + analysis state round-trips through the hash', async ({ page }) => {
  await page.locator('#overlays-panel input[data-analysis="walksheds"]').check();
  expect(await layout(page, 'ov-walksheds')).toBe('visible');
  await expect.poll(() => page.url()).toContain('an=walksheds');

  await page.reload();
  await waitForAnalysis(page);

  await expect(page.locator('#overlays-panel input[data-analysis="walksheds"]')).toBeChecked();
  expect(await layout(page, 'ov-walksheds')).toBe('visible');
});

test('both analysis overlays round-trip as an=islands,walksheds', async ({ page }) => {
  await page.locator('#overlays-panel input[data-analysis="islands"]').check();
  await page.locator('#overlays-panel input[data-analysis="walksheds"]').check();
  await expect.poll(() => page.url()).toContain('an=islands,walksheds');

  await page.reload();
  await waitForAnalysis(page);
  await expect(page.locator('#overlays-panel input[data-analysis="islands"]')).toBeChecked();
  await expect(page.locator('#overlays-panel input[data-analysis="walksheds"]')).toBeChecked();
});

test('stats breakdown shows the per-municipality bar chart (>=40 bars)', async ({ page }) => {
  await page.locator('#stats-panel .stats-toggle').click();
  await expect(page.locator('#stats-panel .muni-chart')).toBeVisible();
  const bars = page.locator('#stats-panel .muni-bar-row');
  expect(await bars.count()).toBeGreaterThanOrEqual(40);
  // Chart is accessible: role=img with a described-by text summary.
  await expect(page.locator('#stats-panel .muni-chart')).toHaveAttribute('role', 'img');
});

test('stats breakdown shows walkability-gap callouts', async ({ page }) => {
  await page.locator('#stats-panel .stats-toggle').click();
  const callouts = page.locator('#stats-panel .stats-callouts');
  await expect(callouts).toBeVisible();
  const txt = await callouts.innerText();
  expect(txt).toMatch(/¼ mile|0\.25|schools/i);
  expect(txt).toMatch(/\d+(\.\d+)?%/); // at least one percentage
});

test('clicking a Metro-North walkshed shows its sidewalk score', async ({ page }) => {
  // Restart at a Metro-North station so a walkshed polygon is in view, with the
  // walkshed overlay enabled via the hash.
  await page.goto('/#13/40.925/-73.905&an=walksheds');
  await waitForAnalysis(page);
  await expect(page.locator('#overlays-panel input[data-analysis="walksheds"]')).toBeChecked();

  // Wait until a walkshed polygon is rendered, then find an interior pixel of
  // that polygon that is NOT covered by the legend (bottom-left DOM overlay).
  const point = await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map: {
          getCanvas: () => HTMLCanvasElement;
          queryRenderedFeatures: (g?: unknown, o?: { layers: string[] }) =>
            Array<{ properties: Record<string, unknown> }>;
        };
      }).__map;
      const canvas = m.getCanvas();
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      const legend = document.getElementById('legend');
      const lb = legend?.getBoundingClientRect();
      const map = document.getElementById('map')!.getBoundingClientRect();
      // Scan a grid of canvas pixels; return the first that hits a walkshed and
      // is clear of the legend rectangle.
      for (let y = Math.floor(h * 0.15); y < h * 0.85; y += 8) {
        for (let x = Math.floor(w * 0.15); x < w * 0.85; x += 8) {
          const feats = m.queryRenderedFeatures(
            [x, y] as unknown as undefined,
            { layers: ['ov-walksheds'] },
          );
          if (!feats || feats.length === 0) continue;
          const pageX = map.left + x;
          const pageY = map.top + y;
          if (lb && pageX >= lb.left && pageX <= lb.right && pageY >= lb.top && pageY <= lb.bottom) {
            continue; // under the legend; skip
          }
          return { x, y };
        }
      }
      return null;
    },
    { timeout: 20000 },
  );
  const p = (await point.jsonValue()) as { x: number; y: number };

  await page.locator('#map').click({ position: { x: p.x, y: p.y } });

  const popup = page.locator('#walkshed-popup');
  await expect(popup).toBeVisible({ timeout: 5000 });
  await expect(popup).toContainText(/walkshed/i);
  await expect(popup).toContainText(/Sidewalk score/i);
});
