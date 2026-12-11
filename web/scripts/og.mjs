// Makes the share picture: a capture of the /og/ page, where the dash code
// draws the poster step of the shipped replay. Needs the built site running:
//   npm run build && npm run preview:site      then      npm run og
// Usage: [SITE=http://localhost:4173] npm run og
import { join } from 'node:path';
import { chromium } from 'playwright';

const SITE = process.env.SITE ?? 'http://localhost:4173';
const OUT = join(import.meta.dirname, '..', 'site', 'public', 'art', 'og.png');

const browser = await chromium.launch();
let code = 0;
try {
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
  await page.goto(`${SITE}/og/`);
  // The page marks itself only once the dash has drawn the poster step.
  await page.waitForFunction(() => document.documentElement.dataset.ogReady === 'SIREN', null, { timeout: 15000 });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: OUT, clip: { x: 0, y: 0, width: 1200, height: 630 } });
  console.log(`og: wrote ${OUT}`);
} catch (e) {
  console.error(`og: ${String(e)}`);
  code = 1;
} finally {
  await browser.close();
}
process.exit(code);
