import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { LATE_AFTER_MS as EVIDENCE_LATE_AFTER_MS } from '../site/src/evidence/compute';
import { initialClient, reduce, screenOf, type Screen } from './client';
import { parseStateObject, WARNING_STATES, type StateObject } from './protocol';
import { GOOD } from './fixtures';
import { parseSteps, stepObject } from './steps';
import {
  AI_OFFLINE_NOTICE,
  REF_LOST_NOTICE,
  ALERT_PULSE_MS,
  announcementOf,
  fmtAge,
  MAX_FLASHES_PER_SECOND,
  SOUND_LATE_AFTER_MS,
  soundWord,
  viewOf,
  type DashView,
} from './view';

/** Every string a view puts on screen or in Details. */
function allText(v: DashView): string {
  return [v.word, v.action, v.line, v.recall, ...v.labels, ...v.notices, ...v.facts.flatMap((f) => [f.k, f.v]), ...v.details.flatMap((d) => [d.k, d.v])]
    .filter(Boolean)
    .join(' | ');
}
const TIME_READING = /\d\s*(ms|s|min)\b/;

describe('a replay shows no time readings, only words', () => {
  it('calls sound fresh up to the late-block rule, and late after it', () => {
    expect(SOUND_LATE_AFTER_MS).toBe(EVIDENCE_LATE_AFTER_MS);
    expect(soundWord(0)).toBe('fresh');
    expect(soundWord(SOUND_LATE_AFTER_MS)).toBe('fresh');
    expect(soundWord(SOUND_LATE_AFTER_MS + 1)).toBe('late');
  });

  it('puts Sound fresh or late in the facts row, and no ms in Details', () => {
    const fresh = viewOf(stateScreen({ source: 'REPLAY', age_ms: 64 }), { replay: true });
    expect(fresh.facts).toContainEqual({ k: 'Sound', v: 'fresh' });
    const late = viewOf(stateScreen({ source: 'REPLAY', age_ms: 5200, state: 'NO_SOUND' }), { replay: true });
    expect(late.facts).toContainEqual({ k: 'Sound', v: 'late' });
    expect(late.details.find((d) => d.k === 'In this state')?.v).toBe('shown live only');
  });

  it('has no time reading on any state, any notice or in Details', () => {
    for (const state of WARNING_STATES) {
      const v = viewOf(stateScreen({ state, source: 'REPLAY', age_ms: 8400, since_ms: 1830, ai: 'OFFLINE', ref: 'LOST' }), { replay: true });
      expect(allText(v), state).not.toMatch(TIME_READING);
    }
  });

  it('has no time reading on any step of the shipped real run', () => {
    const raw = JSON.parse(readFileSync(new URL('../site/public/evidence/replays/wow-final.steps.json', import.meta.url), 'utf8')) as unknown;
    const parsed = parseSteps(raw);
    if (!parsed.ok) throw new Error(parsed.error);
    for (const s of parsed.steps) {
      const v = viewOf(
        { kind: 'state', obj: stepObject(s), sinceMs: 0, lastKnown: null },
        { replay: true, sound: s.sound, recordedSource: s.source, origin: 'QNX 8.0 in QEMU. Recorded sound, not a live mic' },
      );
      expect(allText(v), `seq ${s.seq}`).not.toMatch(TIME_READING);
      expect(v.facts).toContainEqual({ k: 'Sound', v: s.sound });
    }
  });

  it('keeps the readings in live mode, on the screen owner\'s own machine', () => {
    const v = viewOf(stateScreen({ source: 'LIVE', age_ms: 64, state: 'HELD' }));
    expect(v.facts).toContainEqual({ k: 'Sound age', v: '64 ms' });
    expect(v.line).toContain('64 ms');
    expect(v.details.find((d) => d.k === 'In this state')?.v).toMatch(TIME_READING);
  });
});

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
    expect(viewOf(stateScreen({ state: 'SIREN', pattern: 'none', trend: 'unknown' })).line).toBe('Siren detected.');
  });

  it('steps the alert frame no faster than 3 times per second', () => {
    expect(1000 / ALERT_PULSE_MS).toBeLessThanOrEqual(MAX_FLASHES_PER_SECOND);
  });
});

describe('labels and notices', () => {
  it('labels LIVE input on every live state', () => {
    for (const state of WARNING_STATES) {
      expect(viewOf(stateScreen({ state, source: 'LIVE' })).labels).toEqual(['LIVE']);
    }
  });
  it('never labels LIVE on a replay or a placeholder', () => {
    expect(viewOf(stateScreen({ source: 'LIVE' }), { replay: true })).toMatchObject({ labels: [] });
    expect(viewOf(stateScreen({ source: 'LIVE' }), { placeholder: true }).labels).toEqual(['PLACEHOLDER, not a QNX run']);
    for (const source of ['REPLAY', 'MIXED', 'NONE'] as const) {
      expect(viewOf(stateScreen({ source })).labels).not.toContain('LIVE');
    }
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
    expect(viewOf(stateScreen({ source: 'LIVE' }), { origin: 'QNX 8.0 in QEMU' }).labels).toEqual(['LIVE']);
  });
  it('shows the AI OFFLINE line in the words the protocol gives', () => {
    expect(AI_OFFLINE_NOTICE).toBe('AI check offline. The audio detector runs without it');
    expect(REF_LOST_NOTICE).toBe('Stereo reference lost. Using unfiltered input');
    expect(viewOf(stateScreen({ state: 'LISTENING' })).line).toBe('No siren warning.');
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

it.each(['LIVE', 'REPLAY', 'MIXED', 'NONE'])('marks mock %s warnings and recalls', (source) => {
  const text = JSON.stringify({ ...GOOD, source, qnx: 'MOCK BRIDGE, not QNX' });
  const client = reduce(initialClient(0), { type: 'state', text, at: 0 });
  expect(viewOf(screenOf(client, 0)).labels).toContain('MOCK');
  expect(viewOf(screenOf(client, 2000)).labels).toContain('MOCK');
  expect(viewOf(stateScreen({})).labels).not.toContain('MOCK');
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
