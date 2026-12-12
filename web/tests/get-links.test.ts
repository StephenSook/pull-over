/**
 * /get/android/ and /get/ios/ are short links printed as QR codes, so a
 * printed code must keep working when a target moves. They are 307 (not
 * 308) so browsers do not cache them, and each target follows app.json:
 * Android goes to the APK's release page, iPhone goes to /app/ until the
 * App Store address is set and to that address after.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { releasePage, storeReady } from '../site/src/pages/app';
import content from '../site/src/content/app.json';

const WEB = join(import.meta.dirname, '..');

interface Redirect {
  source: string;
  destination: string;
  permanent?: boolean;
  statusCode?: number;
}

function redirect(source: string): Redirect | undefined {
  const cfg = JSON.parse(readFileSync(join(WEB, 'vercel.json'), 'utf8')) as { redirects?: Redirect[] };
  return cfg.redirects?.find((r) => r.source === source);
}

describe('QR short links', () => {
  it('/get/android/ goes to the release page named in app.json', () => {
    const r = redirect('/get/android{/}?');
    expect(r).toBeDefined();
    expect(r?.destination).toBe(content.android.apk.release);
    expect(releasePage(r?.destination ?? '')).toBe(true);
    expect(r?.permanent).toBe(false);
    expect(r?.statusCode).toBeUndefined();
  });

  it('/get/ios/ goes to /app/ until the App Store address is set, then to it', () => {
    const r = redirect('/get/ios{/}?');
    expect(r).toBeDefined();
    const store = content.ios.store.url;
    if (store === '') {
      expect(r?.destination).toBe('/app/');
    } else {
      expect(storeReady(store)).toBe(true);
      expect(r?.destination).toBe(store);
    }
    expect(r?.permanent).toBe(false);
    expect(r?.statusCode).toBeUndefined();
  });
});
