import { test, expect } from '@playwright/test';

test.describe('Data downloads page', () => {
  test('renders manifest from /data/downloads/manifest.json', async ({ page }) => {
    await page.goto('http://localhost:5173/data.html');
    await page.waitForSelector('#downloads-tbody tr td a', { timeout: 10000 });
    const rows = await page.locator('#downloads-tbody tr').count();
    expect(rows).toBeGreaterThanOrEqual(3); // geojson.gz + fgb + parquet
    await expect(page.locator('#downloads-tbody')).toContainText(/\.geojson\.gz/);
    await expect(page.locator('#downloads-tbody')).toContainText(/\.fgb/);
    await expect(page.locator('#downloads-tbody')).toContainText(/\.parquet/);
    await expect(page.locator('#schema-dl')).toContainText(/coverage_type/);
    await expect(page.locator('#citation')).toContainText(/ODbL/);
  });

  test('graceful failure if manifest is missing', async ({ page }) => {
    await page.route('**/data/downloads/manifest.json', (route) => route.fulfill({ status: 404 }));
    await page.goto('http://localhost:5173/data.html');
    await expect(page.locator('#downloads-tbody')).toContainText(/Failed to load/i, { timeout: 5000 });
  });
});
