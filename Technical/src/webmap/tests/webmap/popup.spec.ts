import { test, expect } from '@playwright/test';

// Helper: wait until map + sidewalks-line layer + at least one rendered feature
// are all available. Avoids race conditions where the layer exists but tiles
// haven't yet arrived.
async function waitForLayerWithFeatures(page: import('@playwright/test').Page) {
  await page.waitForFunction(
    () => {
      const m = (window as unknown as {
        __map?: {
          loaded: () => boolean;
          getLayer: (id: string) => unknown;
          queryRenderedFeatures: (
            geom?: unknown,
            opts?: { layers: string[] },
          ) => unknown[];
        };
      }).__map;
      if (!m || !m.loaded() || !m.getLayer('sidewalks-line')) return false;
      const feats = m.queryRenderedFeatures(undefined, { layers: ['sidewalks-line'] });
      return feats.length > 0;
    },
    { timeout: 20000 },
  );
}

// Helper: pick a real rendered sidewalk feature and project its first
// coordinate to canvas pixel space.
async function pickFeaturePoint(page: import('@playwright/test').Page) {
  return page.evaluate(() => {
    const m = (window as unknown as {
      __map: {
        queryRenderedFeatures: (
          geom?: unknown,
          opts?: { layers: string[] },
        ) => Array<{ geometry: { coordinates: unknown }; properties: Record<string, unknown> }>;
        project: (lngLat: [number, number]) => { x: number; y: number };
      };
    }).__map;
    const features = m.queryRenderedFeatures(undefined, { layers: ['sidewalks-line'] });
    if (!features || features.length === 0) return null;
    const f = features[0];
    const coords = f.geometry.coordinates as unknown;
    // Lines are arrays of [lng, lat] pairs; take the first vertex.
    const lngLat = (Array.isArray(coords) && Array.isArray((coords as unknown[])[0])
      ? (coords as [number, number][])[0]
      : (coords as [number, number]));
    const point = m.project(lngLat);
    return { x: point.x, y: point.y, props: f.properties };
  });
}

test('clicking a sidewalk segment opens sidebar with attributes', async ({ page }) => {
  await page.goto('/#14/41.02/-73.78');
  await waitForLayerWithFeatures(page);

  const feature = await pickFeaturePoint(page);
  expect(feature).not.toBeNull();

  await page.locator('#map').click({ position: { x: feature!.x, y: feature!.y } });

  const sidebar = page.locator('#sidebar');
  await expect(sidebar.locator('.popup-attributes')).toBeVisible({ timeout: 3000 });
  await expect(sidebar).toContainText(/Coverage/);
  await expect(sidebar).toContainText(/Left side/);
  await expect(sidebar).toContainText(/Right side/);
  // Coverage label must be one of the friendly forms, not the raw enum.
  await expect(sidebar).toContainText(/No sidewalk|One side|Both sides/);
});

test('close button clears the sidebar', async ({ page }) => {
  await page.goto('/#14/41.02/-73.78');
  await waitForLayerWithFeatures(page);

  const feature = await pickFeaturePoint(page);
  expect(feature).not.toBeNull();
  await page.locator('#map').click({ position: { x: feature!.x, y: feature!.y } });

  await expect(page.locator('#sidebar .popup-attributes')).toBeVisible({ timeout: 3000 });
  await page.locator('#sidebar .close-btn').click();
  await expect(page.locator('#sidebar .popup-attributes')).toHaveCount(0);
});
