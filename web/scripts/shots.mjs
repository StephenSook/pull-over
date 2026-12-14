// Screenshots of every page and every dash state, for a person to look at.
// Needs three servers already running:
//   npm run preview:site   (4173)     npm run preview:dash   (4174)
//   PORT=8091 npm run mock            (the stand-in bridge, not QNX)
// Usage: OUT=/some/folder npm run shots [-- site|dash]
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { chromium, webkit } from 'playwright';

const OUT = process.env.OUT;
if (!OUT) {
  console.error('shots: set OUT to a folder outside the repo');
  process.exit(1);
}
const SITE = process.env.SITE ?? 'http://localhost:4173';
const DASH = process.env.DASH ?? 'http://localhost:4174';
const MOCK = process.env.MOCK ?? 'http://localhost:8091';
const only = process.argv[2] ?? 'all';
// Narrow the site run to one page while fixing it: ONLY_PAGE=home
const onlyPage = process.env.ONLY_PAGE;

const VIEWPORTS = [
  { name: '1440', width: 1440, height: 900 },
  { name: '390', width: 390, height: 844 },
];
const BROWSERS = [
  { name: 'chromium', type: chromium },
  { name: 'webkit', type: webkit },
];

/** scenario on the mock bridge -> the screen key the dash must reach. */
const DASH_STATES = [
  ['listening', 'LISTENING'],
  ['live', 'LISTENING'],
  ['mixed', 'LISTENING'],
  ['siren-right', 'SIREN:right'],
  ['siren-left', 'SIREN:left'],
  ['siren-faults', 'SIREN:right'],
  ['clearing', 'CLEARING'],
  ['inconclusive', 'INCONCLUSIVE'],
  ['no-sound', 'NO_SOUND'],
  ['held', 'HELD'],
  ['restarting', 'RESTARTING'],
  ['state-down', 'STATE_DOWN'],
  ['ai-offline', 'LISTENING'],
  ['lost', 'LINK_LOST'],
  ['lost-siren', 'LINK_LOST'],
  ['error', 'LINK_ERROR'],
];

const SITE_PAGES = [
  ['home', '/'],
  ['judge', '/judge/'],
  ['evidence', '/evidence/'],
  ['how', '/how/'],
  ['app', '/app/'],
];

let captured = false;
const problems = [];
const axeReport = {};

async function axe(page, label) {
  const result = await new AxeBuilder({ page }).analyze();
  axeReport[label] = result.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help, targets: v.nodes.slice(0, 4).map((n) => n.target.join(' ')) }));
  if (result.violations.length > 0) problems.push(`axe ${label}: ${result.violations.map((v) => v.id).join(', ')}`);
}

async function shootDash(browser, bname, vp, dir) {
  for (const theme of ['night', 'day']) {
    for (const [scenario, key] of DASH_STATES) {
      const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      await ctx.addInitScript(
        ([bridge, th]) => {
          localStorage.setItem('pullover.dash.v1', JSON.stringify({ mode: 'live', bridge, replay: '', theme: th }));
        },
        [`${MOCK}/${scenario}`, theme],
      );
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e)));
      await page.goto(`${DASH}/`);
      try {
        await page.waitForSelector(`.po-dash[data-screen="${key}"]`, { timeout: 8000 });
      } catch {
        problems.push(`dash ${bname} ${vp.name} ${theme} ${scenario}: never reached ${key}`);
      }
      await page.waitForTimeout(250);
      // Some screens come and go (LINK ERROR clears on the next stream's first
      // valid frame): wait for the screen again right before the picture.
      await page.waitForSelector(`.po-dash[data-screen="${key}"]`, { timeout: 8000 }).catch(() => {
        problems.push(`dash ${bname} ${vp.name} ${theme} ${scenario}: ${key} did not come back for the picture`);
      });
      await page.screenshot({ path: join(dir, `dash-${scenario}-${theme}-${vp.name}-${bname}.png`) });
      if (theme === 'night' && bname === 'chromium') await axe(page, `dash-${scenario}-${vp.name}`);
      if (errors.length > 0) problems.push(`dash ${scenario}: page errors ${errors.join(' | ')}`);
      await ctx.close();
    }
  }

  // Replay mode, the dialogs and the link-proposal flow.
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
  const page = await ctx.newPage();
  await page.goto(`${DASH}/?replay=1&theme=night`);
  await page.waitForSelector('.po-dash[data-screen="LISTENING"]', { timeout: 20000 });
  await page.screenshot({ path: join(dir, `dash-replay-listening-${vp.name}-${bname}.png`) });
  captured = true;
  await page.waitForSelector('.po-dash[data-screen="SIREN:right"]', { timeout: 15000 });
  await page.screenshot({ path: join(dir, `dash-replay-siren-${vp.name}-${bname}.png`) });
  await page.waitForSelector('.po-dash[data-screen="CLEARING"]', { timeout: 15000 });
  await page.screenshot({ path: join(dir, `dash-replay-clearing-${vp.name}-${bname}.png`) });
  // The second siren, after the stereo crash: the warning with the reference-lost notice.
  await page.waitForFunction(
    () => document.querySelector('.po-dash')?.getAttribute('data-screen') === 'SIREN:right' && document.querySelector('.po-dash__notice') !== null,
    null,
    { timeout: 60000 },
  );
  await page.screenshot({ path: join(dir, `dash-replay-siren-reflost-${vp.name}-${bname}.png`) });
  await page.click('#rp-restart');
  await page.click('#rp-toggle');
  for (const id of ['details', 'pair', 'setup']) {
    await page.click(`[data-open="${id}"]`);
    await page.waitForSelector(`#${id}[open]`);
    if (id === 'pair') {
      // In a replay there is no car: no QR and no address, and the dialog says why.
      const pair = await page.evaluate(() => ({
        qr: document.getElementById('qr')?.hidden === true && document.getElementById('qr')?.childElementCount === 0,
        url: document.getElementById('pair-url')?.hidden === true,
        says: document.getElementById('pair-replay')?.hidden === false,
      }));
      if (!pair.qr || !pair.url || !pair.says) problems.push(`dash replay ${bname} ${vp.name}: Pair phone still shows a code or an address (${JSON.stringify(pair)})`);
    }
    await page.screenshot({ path: join(dir, `dash-dialog-${id}-${vp.name}-${bname}.png`) });
    if (bname === 'chromium') await axe(page, `dash-dialog-${id}-${vp.name}`);
    await page.keyboard.press('Escape');
  }
  await page.goto(`${DASH}/?bridge=${encodeURIComponent(`${MOCK}/siren-left`)}`);
  await page.waitForSelector('#setup[open]');
  await page.screenshot({ path: join(dir, `dash-proposal-ask-${vp.name}-${bname}.png`) });
  await page.click('#setup-form button[type="submit"]');
  await page.waitForSelector('.po-dash[data-screen="SIREN:left"]', { timeout: 8000 });
  await page.screenshot({ path: join(dir, `dash-proposal-confirmed-${vp.name}-${bname}.png`) });
  const stored = await page.evaluate(() => localStorage.getItem('pullover.dash.v1') ?? '');
  if (stored.includes('siren-left')) problems.push('dash: a link-supplied address was written to localStorage');
  await page.goto(`${DASH}/?bridge=${encodeURIComponent('https://evil.example.com:8090')}`);
  await page.waitForSelector('#setup[open]');
  await page.screenshot({ path: join(dir, `dash-proposal-rejected-${vp.name}-${bname}.png`) });
  await ctx.close();
}

async function waitRevealed(page) {
  await page.waitForFunction(() => !document.documentElement.hasAttribute('data-loading'), null, { timeout: 15000 });
  await page.waitForTimeout(1600);
}

/** The dash as the site serves it, at /dash/: its replay files must load from there too. */
async function shootSiteDash(browser, bname, vp, dir) {
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
  const page = await ctx.newPage();
  await page.goto(`${SITE}/dash/?replay=1&theme=night`);
  try {
    await page.waitForSelector('.po-dash[data-screen="LISTENING"]', { timeout: 20000 });
  } catch {
    problems.push(`site /dash/ ${bname} ${vp.name}: the replay did not start`);
  }
  await page.screenshot({ path: join(dir, `site-dash-replay-${vp.name}-${bname}.png`) });
  captured = true;
  await ctx.close();
}

async function shootSite(browser, bname, vp, dir) {
  await shootSiteDash(browser, bname, vp, dir);
  for (const motion of ['normal', 'reduce']) {
    const ctx = await browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      reducedMotion: motion === 'reduce' ? 'reduce' : 'no-preference',
    });
    const tag = `${motion === 'reduce' ? 'rm-' : ''}${vp.name}-${bname}`;
    for (const [name, path] of SITE_PAGES.filter((x) => !onlyPage || x[0] === onlyPage)) {
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e)));
      page.on('console', (m) => {
        if (m.type() === 'error') errors.push(m.text());
      });
      if (name === 'home' && motion === 'normal') {
        // Loader frames on a first visit.
        await page.goto(`${SITE}${path}`, { waitUntil: 'commit' });
        for (const t of [300, 900, 1500, 2100, 2500, 2800, 3100, 3400, 3800]) {
          const now = await page.evaluate(() => performance.now());
          await page.waitForTimeout(Math.max(0, t - now));
          await page.screenshot({ path: join(dir, `site-loader-${String(t).padStart(4, '0')}ms-${tag}.png`) });
        }
      } else {
        await page.goto(`${SITE}${path}`);
      }
      await waitRevealed(page);
      await page.screenshot({ path: join(dir, `site-${name}-top-${tag}.png`) });
      // The whole page before any scrolling: every section must already be
      // there to see (nothing waits at opacity 0 for a scroll that never comes).
      await page.screenshot({ path: join(dir, `site-${name}-full-${tag}.png`), fullPage: true });
      const hiddenSections = await page.evaluate(() =>
        Array.from(document.querySelectorAll('main > .sheet .wrap > *, .foot__inner > *'))
          .filter((el) => el instanceof HTMLElement && !el.hidden && getComputedStyle(el).display !== 'none' && Number(getComputedStyle(el).opacity) < 0.99)
          .map((el) => `${el.tagName.toLowerCase()}.${el.className}`),
      );
      if (hiddenSections.length > 0) problems.push(`site ${name} ${tag}: content waits at low opacity before any scroll: ${hiddenSections.slice(0, 5).join(', ')}`);
      // Step down the page one viewport at a time: pinned sections need real scrolling.
      const height = await page.evaluate(() => document.documentElement.scrollHeight);
      const steps = Math.min(16, Math.ceil(height / vp.height));
      for (let i = 1; i < steps; i++) {
        await page.mouse.wheel(0, vp.height);
        await page.evaluate((y) => window.scrollTo(0, y), i * vp.height);
        await page.waitForTimeout(motion === 'reduce' ? 250 : 1300);
        await page.screenshot({ path: join(dir, `site-${name}-step${String(i).padStart(2, '0')}-${tag}.png`) });
      }
      if (bname === 'chromium') await axe(page, `site-${name}-${tag}`);
      if (name === 'home') {
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(800);
        await page.click('#menu-button');
        await page.waitForTimeout(1500);
        await page.screenshot({ path: join(dir, `site-menu-open-${tag}.png`) });
        if (bname === 'chromium') await axe(page, `site-menu-${tag}`);
        await page.keyboard.press('Escape');
      }
      if (errors.length > 0) problems.push(`site ${name} ${tag}: ${errors.join(' | ')}`);
      await page.close();
    }
    await ctx.close();
  }
}

// Narrow a run while fixing one thing: ONLY_BROWSER=webkit ONLY_VP=390
const onlyBrowser = process.env.ONLY_BROWSER;
const onlyVp = process.env.ONLY_VP;
const browsers = BROWSERS.filter((x) => !onlyBrowser || x.name === onlyBrowser);
const viewports = VIEWPORTS.filter((x) => !onlyVp || x.name === onlyVp);
if (!browsers.length) throw new Error(`Unknown ONLY_BROWSER: ${onlyBrowser}`);
if (!viewports.length) throw new Error(`Unknown ONLY_VP: ${onlyVp}`);
if (onlyPage && !SITE_PAGES.some(([name]) => name === onlyPage)) throw new Error(`Unknown ONLY_PAGE: ${onlyPage}`);
if (!['all', 'site', 'dash'].includes(only)) throw new Error(`Unknown capture target: ${only}`);

for (const b of browsers) {
  const browser = await b.type.launch();
  for (const vp of viewports) {
    mkdirSync(OUT, { recursive: true });
    if (only === 'all' || only === 'dash') await shootDash(browser, b.name, vp, OUT);
    if (only === 'all' || only === 'site') await shootSite(browser, b.name, vp, OUT);
  }
  await browser.close();
}

if (!captured) throw new Error('No screenshots were taken.');
writeFileSync(join(OUT, `axe-${only}.json`), JSON.stringify(axeReport, null, 2));
console.log(problems.length === 0 ? 'shots: no problems found by the script' : `shots: ${problems.length} problems\n${problems.join('\n')}`);
process.exit(problems.length === 0 ? 0 : 1);
