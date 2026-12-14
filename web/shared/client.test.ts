import { describe, expect, it } from 'vitest';
import {
  initialClient,
  LINK_LOST_AFTER_MS,
  reduce,
  screenOf,
  type ClientEvent,
  type ClientState,
} from './client';
import { GOOD } from './fixtures';

function st(over: Record<string, unknown>, at: number): ClientEvent {
  return { type: 'state', text: JSON.stringify({ ...GOOD, ...over }), at };
}
function run(events: ClientEvent[], start = 0): ClientState {
  return events.reduce(reduce, initialClient(start));
}

describe('rule 1: LINK LOST after 1,500 ms without an event or heartbeat', () => {
  it('uses the number the protocol states', () => {
    expect(LINK_LOST_AFTER_MS).toBe(1500);
  });

  it('shows CONNECTING first, then LINK LOST if nothing ever arrives', () => {
    const s = initialClient(1000);
    expect(screenOf(s, 1000 + 1499).kind === 'link' && screenOf(s, 2499)).toMatchObject({ link: 'CONNECTING' });
    expect(screenOf(s, 1000 + 1500)).toMatchObject({ kind: 'link', link: 'LOST' });
  });

  it('is live at 1,499 ms of silence and lost at 1,500 ms', () => {
    const s = run([st({ state: 'LISTENING' }, 100)]);
    expect(screenOf(s, 100 + 1499)).toMatchObject({ kind: 'state' });
    expect(screenOf(s, 100 + 1500)).toMatchObject({ kind: 'link', link: 'LOST' });
  });

  it('a heartbeat keeps the link live', () => {
    const s = run([st({ state: 'LISTENING' }, 0), { type: 'heartbeat', at: 1400 }]);
    expect(screenOf(s, 2899)).toMatchObject({ kind: 'state' });
    expect(screenOf(s, 2900)).toMatchObject({ kind: 'link', link: 'LOST' });
  });

  it('never shows a stale clear state once the link is lost', () => {
    const s = run([st({ state: 'LISTENING' }, 0)]);
    const screen = screenOf(s, 5000);
    expect(screen).toMatchObject({ kind: 'link', link: 'LOST', lastAlert: null });
  });

  it('recalls a SIREN on the LINK LOST screen only with its age', () => {
    const s = run([st({ state: 'SIREN' }, 0), { type: 'heartbeat', at: 400 }]);
    const screen = screenOf(s, 4400);
    expect(screen).toMatchObject({ kind: 'link', link: 'LOST', lastAlert: { state: 'SIREN', ageMs: 4000 } });
  });

  it('counts reconnect heartbeats as contact without refreshing the old warning', () => {
    const s = run([
      st({ state: 'SIREN' }, 100),
      { type: 'closed', at: 200 },
      { type: 'opened', at: 900 },
      { type: 'heartbeat', at: 1000 },
    ]);
    expect(screenOf(s, 2500)).toMatchObject({
      link: 'LOST', silentMs: 1500, lastAlert: { state: 'SIREN', ageMs: 2400 },
    });
  });

  it('does not depend on ticks arriving: a late event still sees the gap', () => {
    // 2,000 ms of silence, then the stream closes and a heartbeat comes on a new stream.
    const s = run([
      st({ state: 'LISTENING' }, 0),
      { type: 'closed', at: 100 },
      { type: 'heartbeat', at: 2100 },
    ]);
    expect(s.link).toBe('CONNECTING');
    expect(screenOf(s, 2100)).toMatchObject({ kind: 'link', link: 'CONNECTING' });
  });

  it('returns to live on a heartbeat when the stream never closed', () => {
    const s = run([st({ state: 'LISTENING' }, 0), { type: 'heartbeat', at: 2000 }]);
    expect(screenOf(s, 2000)).toMatchObject({ kind: 'state' });
  });

  it('after a closed stream, heartbeats alone never bring the old state back', () => {
    const s = run([
      st({ state: 'LISTENING' }, 0),
      { type: 'closed', at: 200 },
      { type: 'heartbeat', at: 600 },
      { type: 'heartbeat', at: 1000 },
      { type: 'heartbeat', at: 1400 },
      { type: 'heartbeat', at: 1800 },
    ]);
    expect(screenOf(s, 1800)).toMatchObject({ kind: 'link', link: 'CONNECTING' });
    const back = reduce(s, st({ state: 'LISTENING', seq: GOOD.seq + 1 }, 1900));
    expect(screenOf(back, 1900)).toMatchObject({ kind: 'state' });
  });

  it('heartbeats with no state object ever do not count as a state', () => {
    const s = run([
      { type: 'heartbeat', at: 400 },
      { type: 'heartbeat', at: 800 },
      { type: 'heartbeat', at: 1200 },
      { type: 'heartbeat', at: 1600 },
    ]);
    expect(screenOf(s, 1600)).toMatchObject({ kind: 'link', link: 'CONNECTING' });
  });
});

describe('rule 2: LINK ERROR on bad input', () => {
  it('malformed JSON shows LINK ERROR', () => {
    const s = run([st({}, 0), { type: 'state', text: '{oops', at: 50 }]);
    expect(screenOf(s, 60)).toMatchObject({ kind: 'link', link: 'ERROR', error: 'malformed JSON' });
    expect(s.errorCount).toBe(1);
  });

  it('an unknown version shows LINK ERROR', () => {
    const s = run([st({ v: 7 }, 0)]);
    expect(screenOf(s, 10)).toMatchObject({ kind: 'link', link: 'ERROR' });
  });

  it('seq going backwards with the same boot_id shows LINK ERROR and keeps the newer object', () => {
    const s = run([st({ seq: 10, state: 'SIREN' }, 0), st({ seq: 9, state: 'LISTENING' }, 50)]);
    expect(screenOf(s, 60)).toMatchObject({ kind: 'link', link: 'ERROR' });
    expect(s.current?.seq).toBe(10);
  });

  it('seq may restart with a new boot_id', () => {
    const s = run([st({ seq: 10 }, 0), st({ seq: 1, boot_id: 'newboot' }, 50)]);
    expect(screenOf(s, 60)).toMatchObject({ kind: 'state' });
    expect(s.current?.seq).toBe(1);
  });

  it('an equal seq is a resend, not an error', () => {
    const s = run([st({ seq: 10 }, 0), st({ seq: 10 }, 50)]);
    expect(s.link).toBe('LIVE');
    expect(s.errorCount).toBe(0);
  });

  it('only a good object on a new stream clears LINK ERROR', () => {
    let s = run([st({ seq: 10 }, 0), { type: 'state', text: 'x', at: 10 }, { type: 'heartbeat', at: 20 }]);
    expect(s.link).toBe('ERROR');
    s = reduce(s, st({ seq: 11 }, 30));
    expect(s.link).toBe('ERROR');
    s = reduce(s, { type: 'opened', at: 40 });
    s = reduce(s, st({ seq: 11 }, 50));
    expect(s.link).toBe('LIVE');
    expect(s.error).toBeNull();
  });

  it('LINK ERROR stays latched through silence', () => {
    const s = run([st({}, 0), { type: 'state', text: 'x', at: 10 }]);
    expect(screenOf(s, 1510)).toMatchObject({ kind: 'link', link: 'ERROR' });
  });
});

describe('rule 4: RESTARTING and STATE_DOWN show the last known state only with its age', () => {
  it('remembers the state before RESTARTING, with the time it was last confirmed', () => {
    const s = run([
      st({ seq: 1, state: 'SIREN' }, 0),
      { type: 'heartbeat', at: 400 },
      st({ seq: 2, state: 'RESTARTING' }, 500),
    ]);
    expect(screenOf(s, 900)).toMatchObject({
      kind: 'state',
      obj: { state: 'RESTARTING' },
      lastKnown: { state: 'SIREN', ageMs: 500 },
    });
  });

  it('keeps the same last known state through RESTARTING then STATE_DOWN', () => {
    const s = run([
      st({ seq: 1, state: 'LISTENING' }, 0),
      st({ seq: 2, state: 'RESTARTING' }, 100),
      st({ seq: 3, state: 'STATE_DOWN' }, 200),
    ]);
    expect(screenOf(s, 300)).toMatchObject({ lastKnown: { state: 'LISTENING', ageMs: 300 } });
  });

  it('has no last known state if the first object is STATE_DOWN', () => {
    const s = run([st({ state: 'STATE_DOWN' }, 0)]);
    expect(screenOf(s, 10)).toMatchObject({ kind: 'state', lastKnown: null });
  });

  it('drops the last known state when a normal state returns', () => {
    const s = run([
      st({ seq: 1, state: 'SIREN' }, 0),
      st({ seq: 2, state: 'RESTARTING' }, 100),
      st({ seq: 1, boot_id: 'after', state: 'LISTENING' }, 200),
    ]);
    expect(screenOf(s, 210)).toMatchObject({ kind: 'state', obj: { state: 'LISTENING' }, lastKnown: null });
  });
});

describe('time in state', () => {
  it('counts on from since_ms while the link is live', () => {
    const s = run([st({ since_ms: 1000 }, 0), { type: 'heartbeat', at: 400 }, { type: 'heartbeat', at: 800 }]);
    expect(screenOf(s, 900)).toMatchObject({ kind: 'state', sinceMs: 1900 });
  });
});
