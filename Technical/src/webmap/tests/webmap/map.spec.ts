import { test, expect } from '@playwright/test';

test('map loads and shows Westchester', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });

  await page.goto('/');
  const canvas = page.locator('#map canvas.maplibregl-canvas');
  await expect(canvas).toBeVisible({ timeout: 10000 });

  // Give the hash a moment to sync
  await page.waitForTimeout(1500);

  const url = page.url();
  expect(url).toMatch(/#\d{1,2}(?:\.\d+)?\/41\.\d+\/-73\.\d+/);

  // Sanity: no fatal console errors (warnings about font tiles etc. allowed)
  const fatal = consoleErrors.filter((e) => /Uncaught|TypeError|ReferenceError/i.test(e));
  expect(fatal, `Console errors: ${fatal.join('\n')}`).toHaveLength(0);
});
