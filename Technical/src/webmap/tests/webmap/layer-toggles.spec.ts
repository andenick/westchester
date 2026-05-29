import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: {
          loaded: () => boolean;
          getLayer: (id: string) => unknown;
        };
      }).__map;
      return !!(
        m &&
        m.loaded() &&
        m.getLayer('sidewalks-line') &&
        m.getLayer('municipalities-line')
      );
    },
    { timeout: 15000 },
  );
});

test('layer toggle panel renders two checkboxes', async ({ page }) => {
  await expect(page.locator('#layer-toggles')).toBeVisible();
  await expect(page.locator('#layer-toggles input[type="checkbox"]')).toHaveCount(2);
  await expect(page.locator('#layer-toggles')).toContainText(/Sidewalk coverage/i);
  await expect(page.locator('#layer-toggles')).toContainText(/Municipal boundaries/i);
});

test('unchecking sidewalks sets visibility to none', async ({ page }) => {
  const cb = page.locator('#layer-toggles input[data-layer-key="sidewalks"]');
  await expect(cb).toBeChecked();
  await cb.uncheck();
  const vis = await page.evaluate(() => {
    return (window as unknown as {
      __map: { getLayoutProperty: (id: string, name: string) => unknown };
    }).__map.getLayoutProperty('sidewalks-line', 'visibility');
  });
  expect(vis).toBe('none');
  await cb.check();
  const vis2 = await page.evaluate(() => {
    return (window as unknown as {
      __map: { getLayoutProperty: (id: string, name: string) => unknown };
    }).__map.getLayoutProperty('sidewalks-line', 'visibility');
  });
  expect(vis2).toBe('visible');
});

test('unchecking municipalities hides all 3 muni sublayers', async ({ page }) => {
  const cb = page.locator('#layer-toggles input[data-layer-key="municipalities"]');
  await cb.uncheck();
  const visStates = await page.evaluate(() => {
    const m = (window as unknown as {
      __map: { getLayoutProperty: (id: string, name: string) => unknown };
    }).__map;
    return ['municipalities-fill', 'municipalities-line', 'municipalities-label'].map((id) =>
      m.getLayoutProperty(id, 'visibility'),
    );
  });
  expect(visStates).toEqual(['none', 'none', 'none']);
});
