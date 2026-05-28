import { test, expect } from '@playwright/test';

test('print-mode hides chrome and shows print-only header', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  await page.waitForFunction(() => (window as any).__map?.loaded?.(), { timeout: 15000 });
  await page.emulateMedia({ media: 'print' });

  const topbarDisplay = await page.locator('#topbar').evaluate((el) => getComputedStyle(el).display);
  expect(topbarDisplay).toBe('none');
  const sidebarDisplay = await page.locator('#sidebar').evaluate((el) => getComputedStyle(el).display);
  expect(sidebarDisplay).toBe('none');
  const searchDisplay = await page.locator('.map-search').evaluate((el) => getComputedStyle(el).display);
  expect(searchDisplay).toBe('none');
  const headerDisplay = await page.locator('.print-only').evaluate((el) => getComputedStyle(el).display);
  expect(headerDisplay).toBe('block');
  const legendVisible = await page.locator('#legend').isVisible();
  expect(legendVisible).toBe(true);
});

test('screen mode (default) hides the print-only header', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  await page.waitForFunction(() => (window as any).__map?.loaded?.(), { timeout: 15000 });
  const headerDisplay = await page.locator('.print-only').evaluate((el) => getComputedStyle(el).display);
  expect(headerDisplay).toBe('none');
});
