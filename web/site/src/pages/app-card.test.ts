// @vitest-environment happy-dom
import { expect, it } from 'vitest';
import content from '../content/app.json';
import { startApp } from './app';

it('the Android card shows one sentence and one link, with the hash and the shell line in a closed Details', () => {
  document.body.innerHTML = '<ul id="app-stores"></ul>';
  startApp();
  const card = document.querySelector('.store')!;
  const fold = card.querySelector('details')!;
  expect(fold.open).toBe(false);
  expect(fold.querySelector('summary')?.textContent).toBe('Details');
  expect(fold.textContent).toContain(content.android.apk.sha256);
  expect(fold.textContent).toContain('shasum -a 256');
  fold.remove();
  expect(card.textContent).not.toMatch(/sha/i);
  expect(card.textContent).toContain('Android will ask before it installs a file from outside the Play Store.');
  expect(Array.from(card.querySelectorAll('a')).map((a) => a.textContent)).toEqual(['Get the Android APK', 'The release page']);
});
