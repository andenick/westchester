import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.goto('http://localhost:5173/');
  await page.waitForSelector('#stats-panel', { timeout: 15000 });
});

test('stats panel renders headline numbers', async ({ page }) => {
  const panel = page.locator('#stats-panel');
  await expect(panel).toBeVisible();
  // 3 headline items
  await expect(panel.locator('.stats-headline li')).toHaveCount(3);
  await expect(panel).toContainText(/segments/);
  await expect(panel).toContainText(/miles/);
  await expect(panel).toContainText(/have sidewalk on/);
});

test('stats panel breakdown toggles open and closed', async ({ page }) => {
  const toggle = page.locator('.stats-toggle');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('#stats-body')).toBeVisible();
  await expect(page.locator('.stats-bars li')).toHaveCount(3);
  await expect(page.locator('.stats-table tbody tr').first()).toBeVisible();
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
});

test('stats panel headline coverage matches v6 source data', async ({ page }) => {
  // v6 source: 622.12 mi (one_side) + 1343.15 mi (both_sides) = 1965.27 mi
  // total 5327.57 mi -> 36.89% any coverage. v6 makes authoritative County
  // sidewalk polygons the primary truth (see METHODOLOGY_v6.md); the headline
  // rises from v5.3's 22.76%. Tolerate the 36.0-37.5% band.
  const headline = await page.locator('.stats-headline li').last().textContent();
  expect(headline).toMatch(/3[67]\.[0-9]%/);
});
