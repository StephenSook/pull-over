import { expect, test } from '@playwright/test';
import { expectAccessible, expectNoSidewaysScroll, still, watch } from './checks';

/** Every page of the built site: axe, no sideways scroll, no script errors, a still. */
const PAGES = [
  ['home', '/'],
  ['judge', '/judge/'],
  ['evidence', '/evidence/'],
  ['how', '/how/'],
  ['app', '/app/'],
] as const;

for (const [name, path] of PAGES) {
  test(`${name} page passes axe and fits the screen`, async ({ page }, info) => {
    const errors = watch(page);
    await page.goto(path);
    // The curtain lifts when the page is ready (site/src/motion/curtain.ts).
    await page.waitForFunction(() => !document.documentElement.hasAttribute('data-loading'), null, { timeout: 15_000 });
    await page.waitForTimeout(1600);
    await expectAccessible(page, name);
    await expectNoSidewaysScroll(page, name);
    await still(page, info, `site-${name}`);
    expect(errors, `${name}: script errors`).toEqual([]);
  });
}

test('the /how/ legend explains only the status words its pieces show', async ({ page }, info) => {
  await page.goto('/how/');
  await page.waitForFunction(() => !document.documentElement.hasAttribute('data-loading'), null, { timeout: 15_000 });
  const pieces = page.locator('#qnx-list .status');
  await expect(pieces.first()).toBeVisible();
  const shown = new Set(await pieces.allTextContents());
  const legend = page.locator('#qnx-legend .status');
  const listed = await legend.allTextContents();
  expect(new Set(listed)).toEqual(shown);
  expect(listed.length).toBe(shown.size);
  await expect(page.locator('#qnx-legend')).not.toContainText('PLANNED');
  await page.locator('#qnx-h').scrollIntoViewIfNeeded();
  await page.waitForTimeout(1600);
  await still(page, info, 'site-how-legend');
});

test('the pinned results on the home page show each limit whole, down to 1280 by 720', async ({ page }, info) => {
  test.skip(!info.project.name.endsWith('-1440'), 'phones stack the results, so nothing is pinned');
  for (const [width, height] of [[1440, 900], [1280, 720]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await page.waitForFunction(() => !document.documentElement.hasAttribute('data-loading'), null, { timeout: 15_000 });
    await expect(page.locator('html')).toHaveClass(/pan-on/);
    // The pin is one window tall and hides what is taller: measure from its top to the last line.
    const bottoms = await page.locator('.moment__limit').evaluateAll((limits) => {
      const top = document.querySelector('.moments__pin')!.getBoundingClientRect().top;
      return limits.map((limit) => limit.getBoundingClientRect().bottom - top);
    });
    expect(bottoms.length).toBe(3);
    for (const bottom of bottoms) expect(bottom, `${width}x${height}`).toBeLessThanOrEqual(height);
  }
});
