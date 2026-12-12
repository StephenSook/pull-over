/**
 * The dash's key for the bottom row of the warning screen (Sound, AI check,
 * Stereo ref). It is plain text in the page, outside the warning screen, so
 * the screen and its fixed lines stay the same as on the phones.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { GOOD } from '../../shared/fixtures';
import { viewOf } from '../../shared/view';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const key = /<dl class="key" id="facts-key"[^>]*>([\s\S]*?)<\/dl>/.exec(html)?.[1] ?? '';
// Each term ends with its colon in the HTML, so the key reads right with no styles.
const terms = [...key.matchAll(/<dt>([^<]*):<\/dt>/g)].map((m) => m[1] ?? '');
const meanings = [...key.matchAll(/<dd>([^<]*)<\/dd>/g)].map((m) => m[1] ?? '');

const state = { kind: 'state' as const, obj: { ...GOOD }, sinceMs: 0, lastKnown: null };
const labels = [
  ...viewOf(state).facts.map((f) => f.k),
  ...viewOf(state, { replay: true, sound: 'fresh' }).facts.map((f) => f.k),
];
const covers = (term: string, label: string): boolean => label === term || label.startsWith(`${term} `);

describe('the key for the bottom row on the dash', () => {
  it('is in the page HTML, between the warning screen and the control bar', () => {
    const screen = html.indexOf('<div id="screen" class="app__screen"></div>');
    const at = html.indexOf('id="facts-key"');
    const bar = html.indexOf('<nav class="bar"');
    expect(screen).toBeGreaterThan(0);
    expect(at).toBeGreaterThan(screen);
    expect(at).toBeLessThan(bar);
  });

  it('explains every label in the bottom row, live and in a replay, and nothing else', () => {
    expect(new Set(labels)).toEqual(new Set(['Sound age', 'Sound', 'AI check', 'Stereo ref']));
    expect(terms.length).toBe(3);
    expect(terms.length).toBe(meanings.length);
    for (const label of labels) expect(terms.some((t) => covers(t, label)), label).toBe(true);
    for (const term of terms) expect(labels.some((l) => covers(term, l)), term).toBe(true);
    for (const m of meanings) expect(m.trim(), m).not.toBe('');
  });

  it('is one short line: few words', () => {
    const text = [...terms, ...meanings].join(' ');
    expect(text.split(/\s+/).length).toBeLessThanOrEqual(24);
  });
});
