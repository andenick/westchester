import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  // Wait for the map to load AND initFilters() to inject #muni-filter.
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: {
          loaded: () => boolean;
          getLayer: (id: string) => unknown;
        };
      }).__map;
      return !!(
        m &&
        m.loaded() &&
        m.getLayer('municipalities-line') &&
        m.getLayer('municipalities-highlight') &&
        document.getElementById('muni-filter')
      );
    },
    { timeout: 15000 },
  );
});

test('municipality dropdown lists ~48 options + All', async ({ page }) => {
  const optionCount = await page.locator('#muni-filter option').count();
  // Westchester has 48 cities/towns/villages; allow tolerance for ETL drift.
  expect(optionCount).toBeGreaterThanOrEqual(40);
  expect(optionCount).toBeLessThanOrEqual(60);
  const firstOption = page.locator('#muni-filter option').first();
  await expect(firstOption).toContainText(/^All \(/);
});

test('selecting a municipality flies to its bbox and highlights it', async ({ page }) => {
  const select = page.locator('#muni-filter');
  const options = await page.locator('#muni-filter option').allTextContents();
  const target = options.find((o) => /Yonkers/i.test(o)) ?? options[1];
  await select.selectOption({ label: target });

  // Let the 800ms flyTo settle.
  await page.waitForTimeout(1200);

  const center = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: { getCenter: () => { lat: number; lng: number } };
    }).__map;
    return m.getCenter();
  });
  // Westchester County rough bbox: ~40.88-41.37 N, -73.99 to -73.48 W.
  // Any selected muni's centroid must land inside.
  expect(center.lat).toBeLessThan(41.45);
  expect(center.lng).toBeLessThan(-73.3);

  const highlightFilter = await page.evaluate(() => {
    return (window as unknown as {
      __map: { getFilter: (id: string) => unknown };
    }).__map.getFilter('municipalities-highlight');
  });
  expect(JSON.stringify(highlightFilter)).toContain(target);

  // Branch A (v6): selecting a municipality ALSO filters the sidewalk segments
  // to that municipality via a composite ['all', ['==', ['get','municipality'], ...]].
  const swFilter = await page.evaluate(() => {
    return (window as unknown as {
      __map: { getFilter: (id: string) => unknown };
    }).__map.getFilter('sidewalks-line');
  });
  expect(JSON.stringify(swFilter)).toContain('municipality');
  expect(JSON.stringify(swFilter)).toContain(target);
});

test('clearing the municipality clears the sidewalks-line filter', async ({ page }) => {
  const select = page.locator('#muni-filter');
  const options = await page.locator('#muni-filter option').allTextContents();
  const target = options.find((o) => /Yonkers/i.test(o)) ?? options[1];
  await select.selectOption({ label: target });
  await page.waitForTimeout(300);
  await select.selectOption({ value: '' });
  const swFilter = await page.evaluate(() => {
    return (window as unknown as {
      __map: { getFilter: (id: string) => unknown };
    }).__map.getFilter('sidewalks-line');
  });
  // No muni + no coverage -> filter reset to null (MapLibre returns undefined).
  expect(swFilter ?? null).toBeNull();
});

test('selecting "All" clears the highlight', async ({ page }) => {
  const select = page.locator('#muni-filter');
  const options = await page.locator('#muni-filter option').allTextContents();
  const target = options.find((o) => /Yonkers/i.test(o)) ?? options[1];
  await select.selectOption({ label: target });
  await page.waitForTimeout(500);
  await select.selectOption({ value: '' });
  const filter = await page.evaluate(() => {
    return (window as unknown as {
      __map: { getFilter: (id: string) => unknown };
    }).__map.getFilter('municipalities-highlight');
  });
  expect(JSON.stringify(filter)).toContain('__none__');
});
