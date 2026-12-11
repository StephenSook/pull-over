import { describe, expect, it } from 'vitest';
import type { Screen } from './client';
import { parseStateObject, WARNING_STATES, type StateObject } from './protocol';
import { GOOD } from './fixtures';
import {
  AI_OFFLINE_NOTICE,
  ALERT_PULSE_MS,
  announcementOf,
  fmtAge,
  MAX_FLASHES_PER_SECOND,
  viewOf,
} from './view';

function obj(over: Partial<StateObject>): StateObject {
  const r = parseStateObject({ ...GOOD, ...over });
  if (!r.ok) throw new Error(r.error);
  return r.value;
}
function stateScreen(over: Partial<StateObject>, lastKnown: Extract<Screen, { kind: 'state' }>['lastKnown'] = null): Screen {
  const o = obj(over);
  return { kind: 'state', obj: o, sinceMs: o.since_ms, lastKnown };
}

describe('every screen has a word, a shape and a tone', () => {
  const screens: Screen[] = [
    ...WARNING_STATES.map((state) => stateScreen({ state })),
    { kind: 'link', link: 'CONNECTING', silentMs: 0, error: null, lastAlert: null },
    { kind: 'link', link: 'LOST', silentMs: 2000, error: null, lastAlert: null },
    { kind: 'link', link: 'ERROR', silentMs: 0, error: 'malformed JSON', lastAlert: null },
  ];

  it('never leaves one out', () => {
    for (const s of screens) {
      const v = viewOf(s);
      expect(v.word).not.toBe('');
      expect(v.shape).not.toBe('');
      expect(v.tone).not.toBe('');
      expect(v.line).not.toBe('');
    }
  });

  it('gives every screen its own word and its own shape, so colour is never the only cue', () => {
    const views = screens.map((s) => viewOf(s));
    expect(new Set(views.map((v) => v.word)).size).toBe(views.length);
    expect(new Set(views.map((v) => v.shape)).size).toBe(views.length);
  });
});

describe('SIREN', () => {
  it('is the only alert, and points to the side QNX gives', () => {
    for (const state of WARNING_STATES) {
      expect(viewOf(stateScreen({ state })).alert).toBe(state === 'SIREN');
    }
    expect(viewOf(stateScreen({ state: 'SIREN', side: 'right' }))).toMatchObject({
      shape: 'arrow-right',
      action: 'PULL OVER RIGHT',
    });
    expect(viewOf(stateScreen({ state: 'SIREN', side: 'left' }))).toMatchObject({
      shape: 'arrow-left',
      action: 'PULL OVER LEFT',
    });
  });

  it('says a trend only when one was measured', () => {
    expect(viewOf(stateScreen({ state: 'SIREN', pattern: 'wail', trend: 'unknown' })).line).toBe('Wail.');
    expect(viewOf(stateScreen({ state: 'SIREN', pattern: 'yelp', trend: 'closer' })).line).toBe('Yelp. Getting closer.');
    expect(viewOf(stateScreen({ state: 'SIREN', pattern: 'none', trend: 'unknown' })).line).toBe('Emergency vehicle near.');
  });

  it('steps the alert frame no faster than 3 times per second', () => {
    expect(1000 / ALERT_PULSE_MS).toBeLessThanOrEqual(MAX_FLASHES_PER_SECOND);
  });
});

describe('labels and notices', () => {
  it('shows no source label for LIVE', () => {
    expect(viewOf(stateScreen({ source: 'LIVE' })).labels).toEqual([]);
  });
  it('labels REPLAY and MIXED on the frame', () => {
    expect(viewOf(stateScreen({ source: 'REPLAY' })).labels).toEqual(['REPLAY']);
    expect(viewOf(stateScreen({ source: 'MIXED' })).labels).toEqual(['MIXED, song mixed in software']);
    expect(viewOf(stateScreen({ source: 'NONE' })).labels).toEqual(['No input']);
    expect(viewOf(stateScreen({ source: 'REPLAY' }), { recordedSource: 'MIXED' }).labels).toEqual([
      'REPLAY, song mixed in software',
    ]);
    expect(viewOf(stateScreen({ source: 'REPLAY' }), { recordedSource: 'NONE' }).labels).toEqual(['REPLAY, no input']);
  });
  it('labels a placeholder on every state', () => {
    for (const state of WARNING_STATES) {
      const v = viewOf(stateScreen({ state, source: 'REPLAY' }), { placeholder: true });
      expect(v.labels).toEqual(['REPLAY', 'PLACEHOLDER, not a QNX run']);
    }
  });
  it('names where a real replay was recorded on every state, after the REPLAY label', () => {
    const origin = 'QNX 8.0 in QEMU. Recorded sound, not a live mic';
    for (const state of WARNING_STATES) {
      for (const recordedSource of ['LIVE', 'REPLAY', 'MIXED'] as const) {
        const v = viewOf(stateScreen({ state, source: 'REPLAY' }), { origin, recordedSource });
        expect(v.labels[0]).toMatch(/^REPLAY/);
        expect(v.labels).toContain(origin);
      }
    }
  });
  it('never shows an origin on a live frame', () => {
    expect(viewOf(stateScreen({ source: 'LIVE' }), { origin: 'QNX 8.0 in QEMU' }).labels).toEqual([]);
  });
  it('shows the AI OFFLINE line in the words the protocol gives', () => {
    expect(AI_OFFLINE_NOTICE).toBe('AI check offline, warnings still work');
    expect(viewOf(stateScreen({ ai: 'OFFLINE', state: 'SIREN' })).notices).toContain(AI_OFFLINE_NOTICE);
    expect(viewOf(stateScreen({ ai: 'OFF' })).notices).toEqual([]);
  });
  it('says when the stereo reference is lost', () => {
    expect(viewOf(stateScreen({ ref: 'LOST' })).notices).toHaveLength(1);
  });
  it('never hides age_ms on a state screen', () => {
    for (const state of WARNING_STATES) {
      const v = viewOf(stateScreen({ state, age_ms: 640 }));
      expect(v.facts).toContainEqual({ k: 'Sound age', v: '640 ms' });
    }
  });
});

describe('older states come only with an age', () => {
  it('RESTARTING and STATE_DOWN recall the last known state with its age', () => {
    const v = viewOf(stateScreen({ state: 'RESTARTING' }, { state: 'SIREN', ageMs: 4200 }));
    expect(v.recall).toBe('Last state: SIREN, 4.2 s ago.');
    expect(viewOf(stateScreen({ state: 'STATE_DOWN' })).recall).toBe('Last state not known.');
  });
  it('LINK LOST recalls a siren with its age and says how long the silence is', () => {
    const v = viewOf({
      kind: 'link',
      link: 'LOST',
      silentMs: 3100,
      error: null,
      lastAlert: { state: 'SIREN', ageMs: 3100, source: 'LIVE' },
    });
    expect(v.word).toBe('LINK LOST');
    expect(v.tone).toBe('link');
    expect(v.line).toContain('3.1 s');
    expect(v.recall).toBe('Last heard: SIREN, 3.1 s ago.');
  });
});

describe('fmtAge', () => {
  it.each([
    [0, '0 ms'],
    [64, '64 ms'],
    [999, '999 ms'],
    [1000, '1.0 s'],
    [9940, '9.9 s'],
    [10_000, '10 s'],
    [59_900, '59 s'],
    [60_000, '1 min 0 s'],
    [125_000, '2 min 5 s'],
  ])('%i ms reads %s', (ms, text) => {
    expect(fmtAge(ms)).toBe(text);
  });
});

describe('announcements', () => {
  it('reads the word, the action and the line once', () => {
    expect(announcementOf(viewOf(stateScreen({ state: 'SIREN', side: 'left', pattern: 'wail', trend: 'unknown' })))).toBe(
      'SIREN. PULL OVER LEFT. Wail.',
    );
  });
});

it.each([
  ['LIVE', false, 'LIVE'],
  ['REPLAY', false, 'REPLAY'],
  ['MIXED', false, 'MIXED, song mixed in software'],
  ['REPLAY', true, 'PLACEHOLDER, not a QNX run'],
] as const)('keeps %s on recalled alerts', (source, placeholder, label) => {
  for (const link of ['LOST', 'ERROR'] as const) {
    expect(viewOf({
      kind: 'link', link, silentMs: 1500, error: null,
      lastAlert: { state: 'SIREN', ageMs: 1500, source },
    }, { placeholder }).labels).toContain(label);
  }
});
