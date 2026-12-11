import { describe, expect, it } from 'vitest';
import {
  countBlocks,
  countCases,
  hex,
  judgeCase,
  K_BLOCKS,
  LATE_AFTER_MS,
  median,
  parseManifest,
  percent,
  timePerState,
  wilson,
} from './compute';

const jsonl = (rows: unknown[]): string => rows.map((r) => JSON.stringify(r)).join('\n');

describe('manifest', () => {
  it('accepts the shipped empty manifest shape', () => {
    expect(parseManifest({ v: 1, logs: [] })).toEqual({ v: 1, logs: [], counted: [] });
    expect(parseManifest({ v: 1, logs: [], counted: 'x' })).toBeNull();
  });
  it('accepts a full entry', () => {
    const sha256 = 'a'.repeat(64);
    const m = parseManifest({ v: 1, logs: [{ file: 'run-01.jsonl', kind: 'blocks', title: 'Normal, run 1', platform: 'QNX 8.0.5 in QEMU', sha256 }] });
    expect(m?.logs[0]).toEqual({ file: 'run-01.jsonl', kind: 'blocks', title: 'Normal, run 1', platform: 'QNX 8.0.5 in QEMU', sha256 });
  });
  it('refuses a path, an unknown kind, a missing platform, a bad hash and another version', () => {
    const base = { file: 'a.jsonl', kind: 'blocks', title: 't', platform: 'p' };
    expect(parseManifest({ v: 1, logs: [{ ...base, file: '../a.jsonl' }] })).toBeNull();
    expect(parseManifest({ v: 1, logs: [{ ...base, file: 'https://x/a.jsonl' }] })).toBeNull();
    expect(parseManifest({ v: 1, logs: [{ ...base, kind: 'vibes' }] })).toBeNull();
    expect(parseManifest({ v: 1, logs: [{ ...base, platform: '' }] })).toBeNull();
    expect(parseManifest({ v: 1, logs: [{ ...base, sha256: 'xyz' }] })).toBeNull();
    expect(parseManifest({ v: 2, logs: [] })).toBeNull();
    expect(parseManifest(null)).toBeNull();
  });
});

describe('blocks', () => {
  it('counts blocks, late blocks and dropped blocks', () => {
    const text = jsonl([
      { seq: 0, stamp_ms: 0, handled_ms: 10 },
      { seq: 1, stamp_ms: 64, handled_ms: 64 + LATE_AFTER_MS }, // exactly two periods: not late
      { seq: 2, stamp_ms: 128, handled_ms: 128 + LATE_AFTER_MS + 1 }, // late
      { seq: 5, stamp_ms: 320, handled_ms: 330 }, // 3 and 4 never seen
      { seq: 6, stamp_ms: 384, handled_ms: 700 }, // late
    ]);
    expect(countBlocks(text)).toEqual({ ok: true, value: { blocks: 5, late: 2, dropped: 2 } });
  });
  it('refuses a file with a bad line instead of counting the rest', () => {
    expect(countBlocks('{"seq":0,"stamp_ms":0,"handled_ms":1}\n{oops')).toEqual({ ok: false, error: 'line 2: malformed JSON' });
    expect(countBlocks(jsonl([{ seq: 0, stamp_ms: 5, handled_ms: 1 }])).ok).toBe(false);
    expect(countBlocks(jsonl([{ seq: 1, stamp_ms: 0, handled_ms: 1 }, { seq: 1, stamp_ms: 64, handled_ms: 65 }])).ok).toBe(false);
    expect(countBlocks(jsonl([{ stamp_ms: 0, handled_ms: 1 }])).ok).toBe(false);
    expect(countBlocks('\n\n')).toEqual({ ok: false, error: 'the file has no lines' });
  });
});

describe('cases', () => {
  it('judges one clip by the written rules', () => {
    expect(judgeCase('siren', 40, 40)).toBe('hit');
    expect(judgeCase('siren', 40, 40 + K_BLOCKS)).toBe('hit');
    expect(judgeCase('siren', 40, 40 + K_BLOCKS + 1)).toBe('miss');
    expect(judgeCase('siren', 40, null)).toBe('miss');
    expect(judgeCase('siren', 40, 40 - K_BLOCKS)).toBe('hit');
    expect(judgeCase('siren', 40, 40 - K_BLOCKS - 1)).toBe('false_alarm');
    expect(judgeCase('no-siren', null, 12)).toBe('false_alarm');
    expect(judgeCase('no-siren', null, null)).toBe('quiet');
  });
  it('counts a file of clips', () => {
    const text = jsonl([
      { clip: 'a', label: 'siren', onset_block: 40, warn_block: 44 },
      { clip: 'b', label: 'siren', onset_block: 40, warn_block: 42 },
      { clip: 'c', label: 'siren', onset_block: 40, warn_block: null },
      { clip: 'd', label: 'siren', onset_block: 40, warn_block: 10 },
      { clip: 'e', label: 'no-siren', onset_block: null, warn_block: null },
      { clip: 'f', label: 'no-siren', onset_block: null, warn_block: 7 },
    ]);
    const r = countCases(text);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.value).toMatchObject({ sirenClips: 4, noSirenClips: 2, hits: 2, misses: 1, falseAlarms: 2, medianLeadBlocks: 3 });
    expect(r.value.hitInterval).toEqual(wilson(2, 4));
  });
  it('refuses a clip row that does not make sense', () => {
    expect(countCases(jsonl([{ label: 'maybe', onset_block: 1, warn_block: 1 }])).ok).toBe(false);
    expect(countCases(jsonl([{ label: 'siren', onset_block: null, warn_block: 1 }])).ok).toBe(false);
    expect(countCases(jsonl([{ label: 'no-siren', onset_block: 3, warn_block: null }])).ok).toBe(false);
    expect(countCases(jsonl([{ label: 'siren', onset_block: 1.5, warn_block: 1 }])).ok).toBe(false);
  });
});

describe('wilson interval', () => {
  it('matches a hand calculation for 8 of 10', () => {
    // p = 0.8, z = 1.959964: centre = (0.8 + z^2/20) / (1 + z^2/10), half = z*sqrt(0.016 + z^2/400) / (1 + z^2/10)
    const z2 = 1.959964 ** 2;
    const centre = (0.8 + z2 / 20) / (1 + z2 / 10);
    const half = (1.959964 * Math.sqrt(0.016 + z2 / 400)) / (1 + z2 / 10);
    const w = wilson(8, 10);
    expect(w?.low).toBeCloseTo(centre - half, 12);
    expect(w?.high).toBeCloseTo(centre + half, 12);
    expect(w?.low).toBeCloseTo(0.49, 2);
    expect(w?.high).toBeCloseTo(0.943, 2);
  });
  it('stays inside 0 to 1 at the ends and is not symmetric there', () => {
    const none = wilson(0, 10);
    const all = wilson(10, 10);
    expect(none?.low).toBe(0);
    expect(none?.high).toBeGreaterThan(0.2);
    expect(all?.high).toBe(1);
    expect(all?.low).toBeLessThan(0.8);
    expect(none?.high).toBeCloseTo(1 - (all?.low ?? 0), 12);
  });
  it('gives no interval when there is no data or the counts are wrong', () => {
    expect(wilson(0, 0)).toBeNull();
    expect(wilson(3, 2)).toBeNull();
    expect(wilson(-1, 2)).toBeNull();
    expect(wilson(1.5, 2)).toBeNull();
  });
  it('gets narrower with more data', () => {
    const a = wilson(8, 10)!;
    const b = wilson(80, 100)!;
    expect(b.high - b.low).toBeLessThan(a.high - a.low);
  });
});

describe('small helpers', () => {
  it('median', () => {
    expect(median([])).toBeNull();
    expect(median([5])).toBe(5);
    expect(median([4, 1, 3])).toBe(3);
    expect(median([4, 1, 3, 2])).toBe(2.5);
  });
  it('time per state adds runs of the same state', () => {
    const t = timePerState([
      { state: 'LISTENING', startMs: 0, endMs: 9000 },
      { state: 'SIREN', startMs: 9000, endMs: 21000 },
      { state: 'LISTENING', startMs: 21000, endMs: 30000 },
    ]);
    expect(Object.fromEntries(t)).toEqual({ LISTENING: 18000, SIREN: 12000 });
  });
  it('hex and percent', () => {
    expect(hex(new Uint8Array([0, 15, 255]).buffer)).toBe('000fff');
    expect(percent(0.5)).toBe('50.0%');
  });
});
