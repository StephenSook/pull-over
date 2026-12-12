import { defineConfig, devices } from '@playwright/test';
import { MOCK_PORT, SITE_PORT } from './e2e/env';

const desk = { width: 1440, height: 900 };
const phone = { width: 390, height: 844 };

/**
 * Browser checks against the built site (run `npm run build` first): axe on
 * every page and the dash, the dash in every state, Chromium and WebKit, at
 * 1440 and 390 px. The stand-in bridge (scripts/mock-bridge.mjs) feeds the
 * dash's live mode. It is not QNX, and it says so in every object.
 */
export default defineConfig({
  testDir: 'e2e',
  testMatch: '**/*.e2e.ts',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: 'list',
  outputDir: 'test-results',
  timeout: 60_000,
  use: { baseURL: `http://127.0.0.1:${SITE_PORT}` },
  webServer: [
    {
      command: 'npm run preview:site -- --host 127.0.0.1',
      url: `http://127.0.0.1:${SITE_PORT}/`,
      reuseExistingServer: !process.env.CI,
    },
    {
      command: 'npm run mock',
      env: { PORT: String(MOCK_PORT) },
      url: `http://127.0.0.1:${MOCK_PORT}/listening/health`,
      reuseExistingServer: !process.env.CI,
    },
  ],
  projects: [
    { name: 'chromium-1440', use: { ...devices['Desktop Chrome'], viewport: desk } },
    { name: 'webkit-1440', use: { ...devices['Desktop Safari'], viewport: desk } },
    { name: 'chromium-390', use: { ...devices['Pixel 7'], viewport: phone } },
    { name: 'webkit-390', use: { ...devices['iPhone 14'], viewport: phone } },
  ],
});
