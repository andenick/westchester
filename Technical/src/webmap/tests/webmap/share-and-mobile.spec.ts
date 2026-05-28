import { test, expect } from '@playwright/test';

test.describe('Share button', () => {
  test.beforeEach(async ({ page, context }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto('http://localhost:5173/');
    await page.waitForFunction(() => document.querySelector('.share-btn'), { timeout: 15000 });
  });

  test('share button renders in topbar nav', async ({ page }) => {
    const btn = page.locator('.share-btn');
    await expect(btn).toBeVisible();
    await expect(btn).toHaveText('Share');
    await expect(btn).toHaveAttribute('aria-label', /shareable link/i);
  });

  test('clicking share copies location.href and shows toast', async ({ page }) => {
    await page.locator('.share-btn').click();
    const toast = page.locator('.share-toast');
    await expect(toast).toBeVisible({ timeout: 1000 });
    await expect(toast).toContainText('Link copied');
    const clipboardText = await page.evaluate(() => navigator.clipboard.readText());
    expect(clipboardText).toContain('http');
  });
});

test.describe('Mobile drawer', () => {
  test.use({ viewport: { width: 375, height: 812 } }); // iPhone X
  test.beforeEach(async ({ page }) => {
    await page.goto('http://localhost:5173/');
    await page.waitForFunction(() => document.getElementById('sidebar-handle'), { timeout: 15000 });
  });

  test('drawer handle renders on mobile and toggles collapsed class', async ({ page }) => {
    const handle = page.locator('#sidebar-handle');
    await expect(handle).toBeVisible();
    await expect(handle).toHaveAttribute('aria-expanded', 'true');
    const sidebar = page.locator('#sidebar');
    await expect(sidebar).not.toHaveClass(/collapsed/);
    await handle.click();
    await expect(sidebar).toHaveClass(/collapsed/);
    await expect(handle).toHaveAttribute('aria-expanded', 'false');
    await handle.click();
    await expect(sidebar).not.toHaveClass(/collapsed/);
  });
});

test.describe('Drawer handle hidden on desktop', () => {
  test('handle is not displayed at >768px width', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto('http://localhost:5173/');
    await page.waitForFunction(() => document.getElementById('sidebar-handle'), { timeout: 15000 });
    // Element exists in DOM but CSS hides it
    const display = await page.locator('#sidebar-handle').evaluate((el) => getComputedStyle(el).display);
    expect(display).toBe('none');
  });
});
