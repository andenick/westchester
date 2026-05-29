import { test, expect } from '@playwright/test';

test('legend renders with three labeled swatches', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  const legend = page.locator('#legend');
  await expect(legend).toBeVisible();
  await expect(legend.locator('.legend-title')).toHaveText(/Sidewalk coverage/i);
  await expect(legend.locator('.swatch')).toHaveCount(3);
  await expect(legend).toContainText('No sidewalk');
  await expect(legend).toContainText('One side');
  await expect(legend).toContainText('Both sides');
});

test('legend can be collapsed and expanded', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  const btn = page.locator('#legend .legend-toggle');
  await expect(btn).toHaveAttribute('aria-expanded', 'true');
  await btn.click();
  await expect(btn).toHaveAttribute('aria-expanded', 'false');
  await expect(btn).toHaveAttribute('aria-label', 'Expand legend');
  await expect(page.locator('#legend .legend-items')).toBeHidden();
  await btn.click();
  await expect(btn).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('#legend .legend-items')).toBeVisible();
});
