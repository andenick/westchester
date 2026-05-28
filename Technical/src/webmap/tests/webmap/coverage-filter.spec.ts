import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.goto('http://localhost:5173/');
  await page.waitForFunction(() => {
    const m = (window as any).__map;
    return m && m.loaded() && m.getLayer('sidewalks-line') && document.getElementById('coverage-filter');
  }, { timeout: 15000 });
});

test('coverage filter dropdown has 4 options', async ({ page }) => {
  const opts = await page.locator('#coverage-filter option').count();
  expect(opts).toBe(4);
  const texts = await page.locator('#coverage-filter option').allTextContents();
  expect(texts).toContain('All');
  expect(texts).toContain('No sidewalk');
  expect(texts).toContain('One side');
  expect(texts).toContain('Both sides');
});

test('selecting "No sidewalk" sets a layer filter to coverage_type=none', async ({ page }) => {
  await page.locator('#coverage-filter').selectOption('none');
  const filter = await page.evaluate(() => (window as any).__map.getFilter('sidewalks-line'));
  expect(JSON.stringify(filter)).toContain('coverage_type');
  expect(JSON.stringify(filter)).toContain('none');
});

test('selecting "All" clears the layer filter', async ({ page }) => {
  await page.locator('#coverage-filter').selectOption('one_side');
  await page.locator('#coverage-filter').selectOption('');
  const filter = await page.evaluate(() => (window as any).__map.getFilter('sidewalks-line'));
  // MapLibre returns undefined for a cleared filter (setFilter(null) -> getFilter() === undefined).
  expect(filter ?? null).toBeNull();
});

test('coverage filter is orthogonal to municipality dropdown (both can be set)', async ({ page }) => {
  // Pick the first non-All muni
  const munis = await page.locator('#muni-filter option').allTextContents();
  const target = munis.find((m) => /Yonkers/i.test(m)) || munis[1];
  await page.locator('#muni-filter').selectOption({ label: target });
  await page.locator('#coverage-filter').selectOption('both_sides');
  // muni highlight should be filtered
  const highlightFilter = await page.evaluate(() => (window as any).__map.getFilter('municipalities-highlight'));
  expect(JSON.stringify(highlightFilter)).toContain(target);
  // sidewalk filter should be coverage_type==both_sides
  const swFilter = await page.evaluate(() => (window as any).__map.getFilter('sidewalks-line'));
  expect(JSON.stringify(swFilter)).toContain('both_sides');
});
