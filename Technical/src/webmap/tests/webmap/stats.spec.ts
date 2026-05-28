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

test('stats panel headline coverage matches v5.3 source data', async ({ page }) => {
  // v5.3 source: 472.82 mi (one_side) + 739.7 mi (both_sides) = 1212.52 mi
  // total 5327.57 mi -> 22.76% any coverage. Spatial-join may shift slightly,
  // so tolerate +/-0.3pp around 22.8%.
  const headline = await page.locator('.stats-headline li').last().textContent();
  expect(headline).toMatch(/22\.[5-9]%|23\.[01]%/);
});
