import { test, expect } from '@playwright/test';

test('about page renders with required sections', async ({ page }) => {
  await page.goto('http://localhost:5173/about.html');
  await expect(page.locator('h2')).toContainText(/About/i);
  await expect(page.locator('main')).toContainText(/Westchester County/i);
  await expect(page.locator('main')).toContainText(/DVRPC/);
  await expect(page.locator('main')).toContainText(/Tile2Net/);
  await expect(page.locator('main')).toContainText(/Acknowledgements/i);
});

test('methodology page lists v6 classification rules and accurate aggregate', async ({ page }) => {
  await page.goto('http://localhost:5173/methodology.html');
  await expect(page.locator('h2')).toContainText(/v6/);
  await expect(page.locator('main')).toContainText(/35 m/);
  await expect(page.locator('main')).toContainText(/100% accuracy/);
  await expect(page.locator('main')).toContainText(/36\.9%/);
  await expect(page.locator('main')).toContainText(/25\.2%/);
  // v5.3 figures should still appear as the historical reference.
  await expect(page.locator('main')).toContainText(/22\.8%/);
});

test('topbar nav links work from main page', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  await page.waitForFunction(() => (window as any).__map?.loaded?.(), { timeout: 15000 });
  await page.locator('#topbar nav a[href="/about.html"]').click();
  await expect(page).toHaveURL(/about\.html$/);
  await expect(page.locator('h2')).toContainText(/About/i);
});
