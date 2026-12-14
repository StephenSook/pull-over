/**
 * Words that described an earlier state of the project. Each check names what
 * is true now and the record it rests on, and keeps the limits that are still
 * true (no App Store link yet).
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const WEB = join(import.meta.dirname, '..');
const read = (...p: string[]): string => readFileSync(join(WEB, ...p), 'utf8');

describe('the judge page code', () => {
  const judge = read('site', 'src', 'pages', 'judge.ts');
  const index = JSON.parse(read('site', 'public', 'evidence', 'replays', 'index.json')) as {
    replays: { file: string; placeholder: boolean; origin?: string }[];
  };

  it('identifies the build for the home drive and the phone recording', () => {
    for (const file of ['wow-final.steps.json', 'wow-siren-under-music.steps.json']) {
      const entry = index.replays.find((r) => r.file === file);
      expect.soft(entry?.origin, file).toMatch(/recorded on build 1\b/i);
    }
    expect.soft(read('site', 'judge', 'index.html')).toMatch(/recorded on build 1\b/i);
  });

  it('does not call the drive a placeholder: the first replay is a recorded QNX run', () => {
    expect(index.replays[0]?.placeholder).toBe(false);
    expect(judge).not.toMatch(/still a placeholder/i);
    // The notice itself stays, for a hand-made file put first in the list.
    expect(judge).toContain('isPlaceholder(first)');
  });
});

describe('the Android README', () => {
  const readme = readFileSync(join(WEB, '..', 'mobile', 'android', 'README.md'), 'utf8');
  const pixel = readFileSync(join(WEB, '..', 'evidence', 'android', 'pixel-release', 'README.md'), 'utf8');

  it('says the locked-phone alert was tested, citing the Pixel release record', () => {
    // The record: the locked Pixel 10 opened the full-screen SIREN alert during a live QNX drive.
    expect(pixel).toContain('With a live drive on the QNX bridge: DONE');
    expect(readme).not.toContain('locked-screen behaviour were outside that run');
    expect(readme).not.toContain('the vibration and notification behavior on a locked phone');
    expect(readme).toContain('evidence/android/pixel-release/README.md');
    expect(readme).toContain('locked Pixel 10');
  });

  it('keeps what is still untested', () => {
    expect(readme).toContain('camera scan of a real dash QR');
    expect(readme).toContain("settings writes with the car's pairing code");
    expect(readme).toContain('full-screen access turned off');
  });
});

describe('the web README on app downloads', () => {
  const readme = read('README.md');
  const app = JSON.parse(read('site', 'src', 'content', 'app.json')) as {
    android: { apk: { url: string; file: string } };
    ios: { store: { url: string } };
  };

  it('names the APK and its GitHub release as app.json does, and says whether the App Store address is empty', () => {
    const tag = /\/releases\/download\/([^/]+)\//.exec(app.android.apk.url)?.[1] ?? '';
    expect(tag).not.toBe('');
    expect(readme).not.toContain('downloads are empty');
    expect(readme).toContain(`\`${tag}\` GitHub Release`);
    expect(readme).toContain(app.android.apk.file);
    // Still true today: the iPhone app has no App Store page. Fill both when it does.
    expect(readme.includes('the App Store address, which is still empty')).toBe(app.ios.store.url === '');
  });
});
