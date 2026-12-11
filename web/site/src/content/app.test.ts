import { describe, expect, it } from 'vitest';
import { apkReady, releasePage, storeReady } from '../pages/app';
import content from './app.json';

const sha = 'a'.repeat(64);
const good = {
  url: 'https://github.com/StephenSook/pull-over/releases/download/v0.1.0/pull-over-0.1.0.apk',
  sha256: sha,
  file: 'pull-over-0.1.0.apk',
  version: '0.1.0',
  release: 'https://github.com/StephenSook/pull-over/releases/tag/v0.1.0',
};

describe('the downloads on /app/', () => {
  it('offers an APK only as a file of our own releases, with its SHA-256', () => {
    expect(apkReady(good)).toBe(true);
    expect(apkReady({ ...good, sha256: '' })).toBe(false);
    expect(apkReady({ ...good, sha256: 'ABC' })).toBe(false);
    expect(apkReady({ ...good, url: 'https://example.com/pull-over.apk' })).toBe(false);
    expect(apkReady({ ...good, url: 'http://github.com/StephenSook/pull-over/releases/download/v0.1.0/pull-over-0.1.0.apk' })).toBe(false);
    expect(apkReady({ ...good, url: 'https://expo.dev/artifacts/eas/abc.apk' })).toBe(false);
    expect(apkReady({ ...good, file: 'another.apk' })).toBe(false);
    expect(apkReady({ ...good, url: '', file: '' })).toBe(false);
    // A path that climbs out of the release folder is refused once the address is parsed.
    expect(apkReady({ ...good, url: 'https://github.com/StephenSook/pull-over/releases/download/../pull-over-0.1.0.apk' })).toBe(false);
    expect(apkReady({ ...good, url: 'https://github.com/StephenSook/pull-over/releases/download/v0.1.0/pull-over-0.1.0.apk?x=1' })).toBe(false);
    expect(apkReady({ ...good, url: 'https://github.com.evil.example/StephenSook/pull-over/releases/download/v0.1.0/pull-over-0.1.0.apk' })).toBe(false);
    expect(releasePage(good.release)).toBe(true);
    // A tag with a name in front is a valid tag.
    expect(apkReady({ ...good, url: 'https://github.com/StephenSook/pull-over/releases/download/android-v0.1.0/pull-over-0.1.0.apk' })).toBe(true);
    expect(releasePage('https://github.com/StephenSook/pull-over/releases/tag/android-v0.1.0')).toBe(true);
    expect(releasePage('https://github.com/StephenSook/pull-over/releases/tag/../../other')).toBe(false);
  });

  it('offers the App Store only with an App Store address', () => {
    expect(storeReady('https://apps.apple.com/us/app/pull-over/id1234567890')).toBe(true);
    expect(storeReady('')).toBe(false);
    expect(storeReady('https://testflight.apple.com/join/abc')).toBe(false);
    expect(storeReady('https://example.com/app')).toBe(false);
    expect(storeReady('https://apps.apple.com/app/id1234567890')).toBe(true);
    // An App Store address that is not an app's page is refused.
    expect(storeReady('https://apps.apple.com/us/music')).toBe(false);
    expect(storeReady('https://apps.apple.com/us/developer/someone/id1')).toBe(false);
  });

  it('the data file is either empty or complete: nothing half-published', () => {
    const apk = content.android.apk;
    const any = [apk.url, apk.sha256, apk.file].some((v) => v !== '');
    if (any) expect(apkReady(apk)).toBe(true);
    const store = content.ios.store.url;
    if (store !== '') expect(storeReady(store)).toBe(true);
    expect(JSON.stringify(content)).not.toMatch(/TODO|FIXME|TBD/);
  });
});
