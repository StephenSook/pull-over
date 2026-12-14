import { byId, h } from '../../../shared/dom';
import content from '../content/app.json';

export interface ApkInfo {
  url: string;
  sha256: string;
  file: string;
  version: string;
  release: string;
}

/** A parsed https address, or null. Parsing first means "..", odd hosts and odd ports can not slip through a pattern. */
function https(url: string): URL | null {
  try {
    const u = new URL(url);
    return u.protocol === 'https:' && u.username === '' && u.password === '' && u.port === '' && u.href === url ? u : null;
  } catch {
    return null;
  }
}

// A tag is any plain name (v0.1.0, android-v0.1.0): letters, digits, dot, dash, underscore, and it starts with a letter or a digit.
const RELEASE_ASSET_PATH = /^\/StephenSook\/pull-over\/releases\/download\/[A-Za-z0-9][\w.-]*\/[\w][\w.-]*\.apk$/;
const RELEASE_PAGE_PATH = /^\/StephenSook\/pull-over\/releases\/tag\/[A-Za-z0-9][\w.-]*$/;
/** An app's own page: /us/app/pull-over/id1234567890, with or without the country and the name. */
const APP_STORE_PATH = /^\/(?:[a-z]{2}\/)?app\/(?:[\w%-]+\/)?id\d+$/;

function onGitHub(url: string, path: RegExp): boolean {
  const u = https(url);
  return u !== null && u.hostname === 'github.com' && u.search === '' && u.hash === '' && path.test(u.pathname);
}

/**
 * An APK is offered only as a file of this project's own GitHub releases,
 * and only together with its SHA-256. Anything else is "coming".
 */
export function apkReady(apk: ApkInfo): boolean {
  return onGitHub(apk.url, RELEASE_ASSET_PATH) && /^[0-9a-f]{64}$/.test(apk.sha256) && apk.file !== '' && apk.url.endsWith(`/${apk.file}`);
}

export function releasePage(url: string): boolean {
  return onGitHub(url, RELEASE_PAGE_PATH);
}

export function storeReady(url: string): boolean {
  const u = https(url);
  return u !== null && u.hostname === 'apps.apple.com' && u.hash === '' && APP_STORE_PATH.test(u.pathname);
}

function androidCard(): HTMLElement {
  const li = h('li', 'store');
  const apk = content.android.apk;
  li.append(h('h3', 'store__h', content.android.name));
  if (!apkReady(apk)) {
    const off = h('span', 'btn btn--big', 'APK coming');
    off.setAttribute('aria-disabled', 'true');
    li.append(off, h('p', 'store__note', 'The Android app will be a file on the GitHub release page, with its SHA-256 here.'));
    return li;
  }
  const a = h('a', 'btn btn--signal btn--big', 'Get the Android APK');
  a.href = apk.url;
  a.rel = 'noopener';
  a.setAttribute('data-plain', '');
  li.append(a, h('p', 'store__note', 'Android will ask before it installs a file from outside the Play Store.'));
  if (releasePage(apk.release)) {
    const rel = h('a', 'link link--signal', 'The release page');
    rel.href = apk.release;
    rel.rel = 'noopener';
    const p = h('p', 'store__note');
    p.append(rel);
    li.append(p);
  }
  // For someone who checks the file: its name, version, hash and how to count it.
  const fold = h('details', 'fold store__fold');
  const facts = h('dl', 'store__facts');
  const add = (k: string, v: HTMLElement | string): void => {
    const row = h('div', '');
    const dd = h('dd', '');
    dd.append(v);
    row.append(h('dt', '', k), dd);
    facts.append(row);
  };
  add('File', apk.file);
  if (apk.version !== '') add('Version', apk.version);
  add('SHA-256', h('span', 'mono', apk.sha256));
  fold.append(
    h('summary', '', 'Details'),
    facts,
    h('p', 'store__note', 'After the download, count the hash yourself (shasum -a 256 on a Mac) and compare.'),
  );
  li.append(fold);
  return li;
}

function iosCard(): HTMLElement {
  const li = h('li', 'store');
  li.append(h('h3', 'store__h', content.ios.name));
  const url = content.ios.store.url;
  if (!storeReady(url)) {
    const off = h('span', 'btn btn--big', 'Sent to the App Store');
    off.setAttribute('aria-disabled', 'true');
    li.append(off, h('p', 'store__note', 'It was in Apple\'s review on December 14, 2026. The code is in mobile/ on GitHub.'));
    return li;
  }
  const a = h('a', 'btn btn--signal btn--big', 'Get it on the App Store');
  a.href = url;
  a.rel = 'noopener';
  li.append(a);
  return li;
}

/** The downloads come from content/app.json. An empty or odd value shows its state in words, never as a dead link. */
export function startApp(): void {
  byId('app-stores').replaceChildren(androidCard(), iosCard());
}
