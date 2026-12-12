// @vitest-environment happy-dom
import { createHash, webcrypto } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { afterEach, expect, it, vi } from 'vitest';
import { showLater } from '../pages/evidence';
import { laterHash, recountLater, sections } from './later';

const text = readFileSync('site/public/evidence/later.json', 'utf8');
const copy = () => JSON.parse(text) as Record<string, (number | string)[][]>;

it('recounts each set from the shipped rows', () => {
  expect(createHash('sha256').update(text).digest('hex')).toBe(laterHash);
  const t = recountLater(copy());
  expect(t.software3_0).toEqual([5, 5, 5, 0, 5, 5, 0, 5, 5, 0, 0]);
  expect(t.room2).toEqual([5, 4, 5]);
  expect(t.music3).toEqual([5, 5, 3]);
  expect(t.mixed0).toEqual([55, 32, 52, 0]);
  expect(t.sound1).toEqual([11, 4, 5, 17, 29, 10, 11]);
  expect(t.mac3).toEqual([1, 1, 5]);
  expect(sections(t)[0]?.rows.map((r) => r[1])).toEqual([
    '130 of 130', '19 / 21 / 22 false alarms', '19 false alarms', '25 false alarms',
    '4 of 8 non-car alarms triggered SIREN',
  ]);
});

it('refuses missing zero rows, duplicates, bad cells and a changed total', () => {
  const raw = copy();
  raw.mac0!.pop();
  expect(() => recountLater(raw)).toThrow('mac0');
  const dup = copy();
  dup.room1![0] = dup.room1![1]!;
  expect(() => recountLater(dup)).toThrow('room1');
  for (const cell of [-1, 0.5, '0', 123]) {
    const changed = copy();
    changed.mixed2![0]![1] = cell;
    expect(() => recountLater(changed)).toThrow('mixed2');
  }
});

afterEach(() => vi.unstubAllGlobals());

it('shows MATCH only after a successful fetch, digest and recount', async () => {
  document.body.innerHTML = '<div id="later-runs"></div>';
  vi.stubGlobal('crypto', webcrypto);
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(text))
    .mockResolvedValueOnce(new Response(text + ' '))
    .mockResolvedValueOnce(new Response(text, { status: 404 }));
  vi.stubGlobal('fetch', fetch);
  await showLater();
  expect(fetch).toHaveBeenCalledWith('/evidence/later.json', { redirect: 'error', cache: 'no-cache' });
  expect(document.querySelectorAll('summary')).toHaveLength(6);
  expect(document.body.textContent.match(/· MATCH/g)).toHaveLength(6);
  expect(document.body.textContent).toContain('31 of 52 hits');
  expect(document.body.textContent).toContain('0 of 9 mixed hits. 27 song-only false alarms.');
  await showLater();
  expect(document.body.textContent).toContain('MISMATCH');
  expect(document.querySelector('table')).toBeNull();
  await showLater();
  expect(document.body.textContent).toContain('File unavailable');
  expect(document.body.textContent).not.toContain('MATCH');
});
