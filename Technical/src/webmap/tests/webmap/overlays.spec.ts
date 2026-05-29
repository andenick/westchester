import { test, expect } from '@playwright/test';

// Task 3.E1 — equity / demographic / destination overlays.

type MapHandle = {
  loaded: () => boolean;
  getLayer: (id: string) => unknown;
  getLayoutProperty: (id: string, name: string) => unknown;
  getPaintProperty: (id: string, name: string) => unknown;
};

function getMap(): MapHandle {
  return (window as unknown as { __map: MapHandle }).__map;
}

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  // Wait for the map, the overlay layers, AND the overlays panel (which mounts
  // after initFilters resolves).
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: { loaded: () => boolean; getLayer: (id: string) => unknown };
      }).__map;
      return !!(
        m &&
        m.loaded() &&
        m.getLayer('ov-demographics') &&
        m.getLayer('ov-svi') &&
        m.getLayer('ov-schools') &&
        document.getElementById('overlays-panel')
      );
    },
    { timeout: 20000 },
  );
});

test('overlays panel renders choropleth picker + destination checkboxes', async ({ page }) => {
  await expect(page.locator('#overlays-panel')).toBeVisible();
  await expect(page.locator('#overlays-panel')).toContainText(/Overlays/i);
  // 6 choropleth radios (None / Demographics / SVI / CEJST / HUD LMI / Priority).
  await expect(page.locator('#overlays-panel input[data-choropleth]')).toHaveCount(6);
  // 4 destination checkboxes (Schools / Metro-North / Parks / Bee-Line) + 1 crashes checkbox.
  await expect(page.locator('#overlays-panel input[data-destination]')).toHaveCount(4);
  await expect(page.locator('#overlays-panel input[data-crashes]')).toHaveCount(1);
});

test('selecting Demographics shows ov-demographics, hides others, reveals var select', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="demographics"]').check();
  await expect(page.locator('#demographic-var-wrap')).toBeVisible();

  const vis = await page.evaluate(() => {
    const m = getMapHandle();
    return {
      demographics: m.getLayoutProperty('ov-demographics', 'visibility'),
      svi: m.getLayoutProperty('ov-svi', 'visibility'),
      cejst: m.getLayoutProperty('ov-cejst', 'visibility'),
      hudlmi: m.getLayoutProperty('ov-hudlmi', 'visibility'),
    };
    function getMapHandle() {
      return (window as unknown as {
        __map: { getLayoutProperty: (id: string, n: string) => unknown };
      }).__map;
    }
  });
  expect(vis.demographics).toBe('visible');
  expect(vis.svi).toBe('none');
  expect(vis.cejst).toBe('none');
  expect(vis.hudlmi).toBe('none');
});

test('switching the demographic variable updates the fill-color paint', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="demographics"]').check();
  await expect(page.locator('#demographic-var-wrap')).toBeVisible();

  const before = await page.evaluate(() =>
    JSON.stringify(
      (window as unknown as {
        __map: { getPaintProperty: (id: string, n: string) => unknown };
      }).__map.getPaintProperty('ov-demographics', 'fill-color'),
    ),
  );

  await page.locator('#demographic-var').selectOption('median_income');

  const after = await page.evaluate(() =>
    JSON.stringify(
      (window as unknown as {
        __map: { getPaintProperty: (id: string, n: string) => unknown };
      }).__map.getPaintProperty('ov-demographics', 'fill-color'),
    ),
  );
  expect(after).not.toBe(before);
  // Income ramp references the green endpoint hex.
  expect(after).toContain('median_income');
});

test('toggling Schools makes ov-schools visible', async ({ page }) => {
  const cb = page.locator('#overlays-panel input[data-destination="schools"]');
  await expect(cb).not.toBeChecked();
  await cb.check();
  const vis = await page.evaluate(() =>
    (window as unknown as {
      __map: { getLayoutProperty: (id: string, n: string) => unknown };
    }).__map.getLayoutProperty('ov-schools', 'visibility'),
  );
  expect(vis).toBe('visible');
});

test('toggling Bee-Line bus stops makes ov-beeline visible', async ({ page }) => {
  const cb = page.locator('#overlays-panel input[data-destination="beeline"]');
  await expect(cb).not.toBeChecked();
  await cb.check();
  const vis = await page.evaluate(() =>
    (window as unknown as {
      __map: { getLayoutProperty: (id: string, n: string) => unknown };
    }).__map.getLayoutProperty('ov-beeline', 'visibility'),
  );
  expect(vis).toBe('visible');
});

test('selecting SVI shows ov-svi and hides ov-demographics', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="demographics"]').check();
  await page.locator('#overlays-panel input[data-choropleth="svi"]').check();
  const vis = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: { getLayoutProperty: (id: string, n: string) => unknown };
    }).__map;
    return {
      svi: m.getLayoutProperty('ov-svi', 'visibility'),
      demographics: m.getLayoutProperty('ov-demographics', 'visibility'),
    };
  });
  expect(vis.svi).toBe('visible');
  expect(vis.demographics).toBe('none');
  await expect(page.locator('#demographic-var-wrap')).toBeHidden();
});

test('choropleth None hides all choropleth layers', async ({ page }) => {
  await page.locator('#overlays-panel input[data-choropleth="svi"]').check();
  await page.locator('#overlays-panel input[data-choropleth="none"]').check();
  const vis = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: { getLayoutProperty: (id: string, n: string) => unknown };
    }).__map;
    return ['ov-demographics', 'ov-svi', 'ov-cejst', 'ov-hudlmi'].map((id) =>
      m.getLayoutProperty(id, 'visibility'),
    );
  });
  expect(vis).toEqual(['none', 'none', 'none', 'none']);
});
