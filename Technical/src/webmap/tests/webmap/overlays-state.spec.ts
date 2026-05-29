import { test, expect } from '@playwright/test';

// Task 3.E2 — bivariate priority view, overlay URL-hash sync, opacity slider.

async function waitForOverlays(page: import('@playwright/test').Page): Promise<void> {
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: { loaded: () => boolean; getLayer: (id: string) => unknown };
      }).__map;
      return !!(
        m &&
        m.loaded() &&
        m.getLayer('ov-bivariate') &&
        m.getLayer('ov-demographics') &&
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

function paint(page: import('@playwright/test').Page, id: string, prop: string): Promise<unknown> {
  return page.evaluate(
    ([layerId, p]) =>
      (window as unknown as {
        __map: { getPaintProperty: (id: string, n: string) => unknown };
      }).__map.getPaintProperty(layerId, p),
    [id, prop],
  );
}

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await waitForOverlays(page);
});

test('Priority choropleth shows the bivariate layer + bivariate legend', async ({ page }) => {
  // 6 choropleth radios now (None / Demographics / SVI / CEJST / HUD LMI / Priority).
  await expect(page.locator('#overlays-panel input[data-choropleth]')).toHaveCount(6);
  await page.locator('#overlays-panel input[data-choropleth="priority"]').check();

  expect(await layout(page, 'ov-bivariate')).toBe('visible');
  expect(await layout(page, 'ov-demographics')).toBe('none');
  expect(await layout(page, 'ov-cejst')).toBe('none');

  // Bivariate 2x2 legend renders with axis labels.
  await expect(page.locator('#overlay-bivariate-legend')).toBeVisible();
  await expect(page.locator('#overlay-bivariate-legend')).toContainText('Sidewalk coverage');
  await expect(page.locator('#overlay-bivariate-legend')).toContainText('Disadvantaged');
  await expect(page.locator('#overlay-bivariate-legend .bivariate-cell')).toHaveCount(4);
});

test('demographics + variable round-trips through the URL hash', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="demographics"]').check();
  await page.locator('#demographic-var').selectOption('pct_poverty');

  await expect.poll(() => page.url()).toContain('ov=demographics:pct_poverty');

  // Reload the SAME url — the restored state must drive both the UI and the map.
  await page.reload();
  await waitForOverlays(page);

  await expect(page.locator('#overlays-panel input[data-choropleth="demographics"]')).toBeChecked();
  expect(await layout(page, 'ov-demographics')).toBe('visible');
  await expect(page.locator('#demographic-var')).toHaveValue('pct_poverty');
});

test('priority choropleth round-trips through the URL hash', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="priority"]').check();
  await expect.poll(() => page.url()).toContain('ov=priority');

  await page.reload();
  await waitForOverlays(page);

  await expect(page.locator('#overlays-panel input[data-choropleth="priority"]')).toBeChecked();
  expect(await layout(page, 'ov-bivariate')).toBe('visible');
});

test('toggling Schools adds dest=schools to the hash and restores on reload', async ({ page }) => {
  await page.locator('#overlays-panel input[data-destination="schools"]').check();
  await expect.poll(() => page.url()).toContain('dest=schools');

  await page.reload();
  await waitForOverlays(page);

  await expect(page.locator('#overlays-panel input[data-destination="schools"]')).toBeChecked();
  expect(await layout(page, 'ov-schools')).toBe('visible');
});

test('toggling Bee-Line bus stops adds dest=beeline to the hash and restores on reload', async ({ page }) => {
  await page.locator('#overlays-panel input[data-destination="beeline"]').check();
  await expect.poll(() => page.url()).toContain('dest=beeline');

  await page.reload();
  await waitForOverlays(page);

  await expect(page.locator('#overlays-panel input[data-destination="beeline"]')).toBeChecked();
  expect(await layout(page, 'ov-beeline')).toBe('visible');
});

test('opacity slider live-updates the active choropleth fill-opacity', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="demographics"]').check();
  const slider = page.locator('#overlay-opacity');
  await expect(slider).toBeVisible();
  await expect(slider).toHaveAttribute('aria-label', /opacity/i);

  await slider.fill('0.3');
  await slider.dispatchEvent('input');

  expect(await paint(page, 'ov-demographics', 'fill-opacity')).toBeCloseTo(0.3, 5);
});

test('destination points sit ABOVE the sidewalk line in the layer order', async ({ page }) => {
  const order = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: { getStyle: () => { layers: Array<{ id: string }> } };
    }).__map;
    const ids = m.getStyle().layers.map((l) => l.id);
    return {
      sidewalks: ids.indexOf('sidewalks-line'),
      schools: ids.indexOf('ov-schools'),
      bivariate: ids.indexOf('ov-bivariate'),
    };
  });
  expect(order.schools).toBeGreaterThan(order.sidewalks); // points above lines
  expect(order.bivariate).toBeLessThan(order.sidewalks); // fills below lines
});
