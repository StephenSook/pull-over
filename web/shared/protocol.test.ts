import { describe, expect, it } from 'vitest';
import { GOOD } from './fixtures';
import { parseStateJson, parseStateObject, WARNING_STATES } from './protocol';

describe('parseStateObject', () => {
  it('accepts the example object from the protocol document', () => {
    const r = parseStateObject(GOOD);
    expect(r.ok).toBe(true);
    if (r.ok) expect(r.value).toEqual(GOOD);
  });

  it('accepts every state the protocol lists', () => {
    for (const state of WARNING_STATES) {
      expect(parseStateObject({ ...GOOD, state }).ok).toBe(true);
    }
  });

  it('ignores extra fields such as t_ms', () => {
    const r = parseStateObject({ ...GOOD, t_ms: 5 });
    expect(r.ok).toBe(true);
    if (r.ok) expect('t_ms' in r.value).toBe(false);
  });

  it('refuses an unknown protocol version', () => {
    const r = parseStateObject({ ...GOOD, v: 2 });
    expect(r).toEqual({ ok: false, error: 'unknown protocol version 2' });
  });

  it.each([
    ['a missing field', (({ ai: _ai, ...rest }) => rest)(GOOD)],
    ['an unknown state', { ...GOOD, state: 'CLEAR' }],
    ['a negative age', { ...GOOD, age_ms: -1 }],
    ['a fractional seq', { ...GOOD, seq: 1.5 }],
    ['a string pid', { ...GOOD, procs: { mic: '1' } }],
    ['an unknown side', { ...GOOD, side: 'up' }],
    ['an unknown source', { ...GOOD, source: 'FAKE' }],
    ['an array', [GOOD]],
    ['null', null],
  ])('refuses %s', (_name, raw) => {
    expect(parseStateObject(raw).ok).toBe(false);
  });
});

describe('parseStateJson', () => {
  it('reports malformed JSON as an error', () => {
    expect(parseStateJson('{"v":1,')).toEqual({ ok: false, error: 'malformed JSON' });
  });
  it('parses good JSON', () => {
    expect(parseStateJson(JSON.stringify(GOOD)).ok).toBe(true);
  });
});
