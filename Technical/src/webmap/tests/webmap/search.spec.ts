import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await page.waitForFunction(
    () => {
      const m = (window as unknown as { __map?: { loaded: () => boolean } }).__map;
      return !!(m && m.loaded() && document.querySelector('.map-search-input'));
    },
    { timeout: 15000 },
  );
});

test('search input renders top-right with aria-label', async ({ page }) => {
  const input = page.locator('.map-search-input');
  await expect(input).toBeVisible();
  await expect(input).toHaveAttribute('placeholder', /Search/);
  await expect(input).toHaveAttribute('aria-label', /Westchester/i);
});

test('typing a query debounces and shows results from Nominatim', async ({ page }) => {
  // Stub Nominatim — never hit the real server in CI (OSM policy + flakiness).
  await page.route('https://nominatim.openstreetmap.org/**', (route) => {
    void route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        {
          display_name: 'White Plains, Westchester County, NY, USA',
          lat: '41.0339',
          lon: '-73.7629',
        },
        {
          display_name: 'White Plains Rd, Yonkers, Westchester County, NY, USA',
          lat: '40.9476',
          lon: '-73.8567',
        },
      ]),
    });
  });
  const input = page.locator('.map-search-input');
  await input.fill('White Plains');
  await page.waitForTimeout(450); // 300 ms debounce + buffer for fetch
  const results = page.locator('.map-search-results li');
  await expect(results).toHaveCount(2);
  await expect(results.first()).toContainText('White Plains');
});

test('clicking a result flies the map to that location', async ({ page }) => {
  await page.route('https://nominatim.openstreetmap.org/**', (route) => {
    void route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        { display_name: 'White Plains, NY', lat: '41.0339', lon: '-73.7629' },
      ]),
    });
  });
  await page.locator('.map-search-input').fill('White Plains');
  await page.waitForTimeout(450);
  await page.locator('.map-search-results li').first().click();
  await page.waitForTimeout(900); // flyTo duration is 800 ms
  const center = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: { getCenter: () => { lat: number; lng: number } };
    }).__map;
    return m.getCenter();
  });
  expect(Math.abs(center.lat - 41.0339)).toBeLessThan(0.01);
  expect(Math.abs(center.lng - -73.7629)).toBeLessThan(0.01);
});

test('Escape clears the search', async ({ page }) => {
  await page.route('https://nominatim.openstreetmap.org/**', (route) => {
    void route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: '[]',
    });
  });
  const input = page.locator('.map-search-input');
  await input.fill('xyz');
  await input.press('Escape');
  await expect(input).toHaveValue('');
});
