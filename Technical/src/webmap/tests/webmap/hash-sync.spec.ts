import { test, expect } from '@playwright/test';

// Note on the about:blank dance in the "reload with hash" tests:
// Going from `/` (no hash) to `/#hash` is treated by the browser as a hashchange
// only — main.ts does NOT re-run, so readHashIntoStore() never fires. Real users
// arriving at a shared link from a fresh tab trigger a full load, which is what
// we want to simulate. `goto('about:blank')` forces a full document teardown
// before the hash-bearing navigation.

test.beforeEach(async ({ page }) => {
  await page.goto('http://localhost:5173/');
  await page.waitForFunction(() => {
    const m = (window as any).__map;
    return m && m.loaded() && document.getElementById('coverage-filter');
  }, { timeout: 15000 });
});

test('initial hash includes layers= param', async ({ page }) => {
  await page.waitForTimeout(800);
  expect(page.url()).toMatch(/layers=/);
});

test('toggling a layer updates the hash', async ({ page }) => {
  await page.locator('#layer-toggles input[data-layer-key="municipalities"]').uncheck();
  await page.waitForTimeout(300);
  // After unchecking municipalities, only 's' should be present.
  expect(page.url()).toMatch(/layers=s(&|$)/);
});

test('selecting a coverage class updates hash', async ({ page }) => {
  await page.locator('#coverage-filter').selectOption('none');
  await page.waitForTimeout(300);
  expect(page.url()).toMatch(/cov=none/);
});

test('reloading with cov=both_sides in hash restores the filter on sidewalks-line', async ({ page }) => {
  await page.goto('about:blank');
  await page.goto('http://localhost:5173/#11/41.05/-73.78&layers=s,m&cov=both_sides');
  await page.waitForFunction(() => {
    const m = (window as any).__map;
    return m && m.loaded() && m.getLayer('sidewalks-line') && document.getElementById('coverage-filter');
  }, { timeout: 15000 });
  const value = await page.locator('#coverage-filter').inputValue();
  expect(value).toBe('both_sides');
  const filter = await page.evaluate(() => (window as any).__map.getFilter('sidewalks-line'));
  expect(JSON.stringify(filter)).toContain('both_sides');
});

test('reloading with muni=Yonkers in hash flies camera there', async ({ page }) => {
  await page.goto('about:blank');
  await page.goto('http://localhost:5173/#11/41.05/-73.78&layers=s,m&muni=Yonkers');
  await page.waitForFunction(() => {
    const m = (window as any).__map;
    return m && m.loaded() && document.getElementById('muni-filter');
  }, { timeout: 15000 });
  await page.waitForTimeout(1500);
  const muniValue = await page.locator('#muni-filter').inputValue();
  expect(muniValue).toBe('Yonkers');
  // The highlight layer filter should mention Yonkers
  const hf = await page.evaluate(() => (window as any).__map.getFilter('municipalities-highlight'));
  expect(JSON.stringify(hf)).toContain('Yonkers');
});
