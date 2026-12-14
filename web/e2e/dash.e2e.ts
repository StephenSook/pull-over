import { expect, test, type Page } from '@playwright/test';
import { expectAccessible, expectNoSidewaysScroll, still, watch } from './checks';
import { MOCK } from './env';

/**
 * The dash as the site serves it (/dash/), fed by the stand-in bridge
 * (scripts/mock-bridge.mjs, not QNX). Each scenario must reach its screen;
 * then axe, the key under the screen, the input word, and a still.
 */
const STATES = [
  // scenario, screen key, input word the stream's `source` gives (null: no state frame shown)
  ['listening', 'LISTENING', 'REPLAY'],
  ['live', 'LISTENING', 'LIVE'],
  ['mixed', 'LISTENING', 'MIXED, song mixed in software'],
  ['no-input', 'LISTENING', 'No input'],
  ['siren-right', 'SIREN:right', 'REPLAY'],
  ['siren-left', 'SIREN:left', 'REPLAY'],
  ['siren-passing', 'SIREN:right', 'REPLAY'],
  ['siren-faults', 'SIREN:right', 'REPLAY'],
  ['clearing', 'CLEARING', 'REPLAY'],
  ['inconclusive', 'INCONCLUSIVE', 'REPLAY'],
  ['no-sound', 'NO_SOUND', 'REPLAY'],
  ['held', 'HELD', 'REPLAY'],
  ['restarting', 'RESTARTING', null],
  ['state-down', 'STATE_DOWN', null],
  ['ai-offline', 'LISTENING', 'REPLAY'],
  ['lost', 'LINK_LOST', null],
  ['lost-siren', 'LINK_LOST', null],
  ['error', 'LINK_ERROR', null],
] as const;

// Every dash test reads the stand-in bridge. Fail at once if something else answers on its port.
test.beforeAll(async ({ playwright }) => {
  const api = await playwright.request.newContext();
  const res = await api.get(`${MOCK}/listening/state.json`);
  const body = (await res.json()) as { qnx?: unknown };
  await api.dispose();
  expect(body.qnx, `the server on ${MOCK} is not the stand-in bridge`).toBe('MOCK BRIDGE, not QNX');
});

const KEY = "Sound: how new the last sound is. AI check: ON when the helper program runs. Stereo ref: the stereo's signal the filter uses.";

async function openLive(page: Page, scenario: string, theme: 'night' | 'day'): Promise<void> {
  await page.addInitScript(
    ([bridge, th]) => {
      localStorage.setItem('pullover.dash.v1', JSON.stringify({ mode: 'live', bridge, replay: '', theme: th }));
    },
    [`${MOCK}/${scenario}`, theme] as const,
  );
  await page.goto('/dash/');
}

async function onScreen(page: Page, key: string): Promise<void> {
  await page.locator(`.po-dash[data-screen="${key}"]`).waitFor({ timeout: 10_000 });
}

/** The key is plain text in the page, whole, on screen, and never moves. */
async function expectKey(page: Page): Promise<void> {
  const key = page.locator('#facts-key');
  await expect(key).toBeVisible();
  expect((await key.innerText()).replace(/\s+/g, ' ').trim()).toBe(KEY);
  const box = await key.boundingBox();
  const height = page.viewportSize()?.height ?? 0;
  expect(box, 'key has a box').not.toBeNull();
  expect(box!.y + box!.height, 'key ends inside the screen').toBeLessThanOrEqual(height + 0.5);
  expect(await key.evaluate((el) => el.getAnimations({ subtree: true }).length)).toBe(0);
  // Order on screen: the warning screen, then the key, then the replay controls and the bar.
  const tops = await page.evaluate(() => {
    const box = (sel: string): { top: number; bottom: number } | null => {
      const el = document.querySelector(sel);
      if (!(el instanceof HTMLElement) || el.hidden) return null;
      const r = el.getBoundingClientRect();
      return { top: r.top, bottom: r.bottom };
    };
    return { screen: box('#screen'), key: box('#facts-key'), replay: box('#replaybar'), bar: box('nav.bar') };
  });
  expect(tops.screen!.bottom, 'key sits under the warning screen').toBeLessThanOrEqual(tops.key!.top + 0.5);
  if (tops.replay) expect(tops.key!.bottom, 'replay controls sit under the key').toBeLessThanOrEqual(tops.replay.top + 0.5);
  expect(tops.key!.bottom, 'bar sits under the key').toBeLessThanOrEqual(tops.bar!.top + 0.5);
}

for (const theme of ['night', 'day'] as const) {
  for (const [scenario, screen, word] of STATES) {
    test(`dash ${scenario} (${theme}): reaches ${screen}, passes axe, shows the key`, async ({ page }, info) => {
      const errors = watch(page);
      await openLive(page, scenario, theme);
      await onScreen(page, screen);
      await page.waitForTimeout(250);
      // Some screens come and go (LINK ERROR clears on the next stream's first frame).
      await onScreen(page, screen);
      await expectKey(page);
      if (word !== null) {
        await expect(page.locator('.po-dash__labels .po-dash__label').first()).toHaveText(word);
      }
      if (word !== null || scenario === 'lost-siren') {
        await expect(page.getByText('MOCK', { exact: true })).toBeVisible();
      }
      await expectNoSidewaysScroll(page, `dash ${scenario}`);
      await expectAccessible(page, `dash ${scenario} ${theme}`);
      await still(page, info, `dash-${scenario}-${theme}`);
      expect(errors.filter((e) => e.startsWith('pageerror')), 'page errors').toEqual([]);
    });
  }
}

// The trend word sits in the line under the arrow, only while SIREN is up and only when the
// bridge sends a measured trend; "unknown" adds no word.
for (const [scenario, line] of [
  ['siren-left', 'Yelp. Getting closer.'],
  ['siren-passing', 'Wail. Passing.'],
  ['siren-right', 'Wail.'],
  ['clearing', null],
] as const) {
  test(`dash ${scenario}: the trend word under the arrow`, async ({ page }) => {
    await openLive(page, scenario, 'night');
    await onScreen(page, scenario === 'clearing' ? 'CLEARING' : scenario === 'siren-left' ? 'SIREN:left' : 'SIREN:right');
    const lineEl = page.locator('.po-dash__main .po-dash__line');
    const text = (await lineEl.innerText()).trim();
    if (line !== null) {
      expect(text).toBe(line);
      await expect(lineEl).toBeVisible();
    } else {
      expect(text).not.toMatch(/Getting closer|Passing|Steady/);
    }
    if (scenario === 'siren-right') expect(text).not.toMatch(/Getting closer|Passing|Steady/);
  });
}

test('during a warning nothing moves but the alert frame, at 1 step per second', async ({ page }) => {
  await openLive(page, 'siren-right', 'night');
  await onScreen(page, 'SIREN:right');
  await page.waitForTimeout(400);
  const running = await page.evaluate(() =>
    document.getAnimations().map((a) => {
      const effect = a.effect as KeyframeEffect | null;
      const target = effect?.target;
      return {
        kind: a.constructor.name,
        name: 'animationName' in a ? String(a.animationName) : '',
        onDash: target instanceof Element && target.classList.contains('po-dash'),
        pseudo: effect?.pseudoElement ?? null,
        ms: Number(effect?.getTiming().duration ?? 0),
      };
    }),
  );
  expect(running).toEqual([{ kind: 'CSSAnimation', name: 'po-dash-pulse', onDash: true, pseudo: '::after', ms: 1000 }]);
  // One flash per cycle: under 3 per second needs a cycle longer than a third of a second.
  for (const a of running) expect(a.ms).toBeGreaterThan(1000 / 3);
});

test('a replay warning closes Details and keeps the controls clear', async ({ page }) => {
  await page.clock.install();
  await page.goto('/dash/?replay=1');
  await expect(page.locator('#rp-pos')).toHaveText(/^Step /);
  await page.click('[data-open="details"]');
  await expect(page.locator('#details')).toBeVisible();
  await page.clock.runFor(14_500);
  await onScreen(page, 'SIREN:right');
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(page.locator('[data-open]:disabled')).toHaveCount(3);
});

test('dash replay and its dialogs pass axe', async ({ page }, info) => {
  await page.goto('/dash/?replay=1&theme=night');
  await onScreen(page, 'LISTENING');
  await page.click('#rp-toggle');
  await expect(page.locator('.po-dash__labels .po-dash__label').first()).toHaveText(/^REPLAY/);
  await expectKey(page);
  await expectAccessible(page, 'dash replay');
  await still(page, info, 'dash-replay');
  for (const id of ['details', 'pair', 'setup']) {
    await page.click(`[data-open="${id}"]`);
    await page.locator(`#${id}[open]`).waitFor();
    await expectAccessible(page, `dash dialog ${id}`);
    await still(page, info, `dash-dialog-${id}`);
    await page.keyboard.press('Escape');
    await expect(page.locator(`#${id}[open]`)).toHaveCount(0);
  }
});
