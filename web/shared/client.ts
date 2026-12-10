/**
 * Client rules from docs/STATE-PROTOCOL.md as one pure reducer.
 *
 * The transport feeds events in; `screenOf` says what to show at a given
 * moment. Nothing here touches the network or the clock, so every rule is
 * testable with plain numbers.
 */
import { parseStateJson, type StateObject, type WarningState } from './protocol';

/** Rule 1: no event or heartbeat for this long shows LINK LOST. */
export const LINK_LOST_AFTER_MS = 1500;

export type Link = 'CONNECTING' | 'LIVE' | 'LOST' | 'ERROR';

export interface LastKnown {
  state: WarningState;
  /** Client clock time when the link last confirmed that state. */
  at: number;
}

export interface ClientState {
  link: Link;
  startedAt: number;
  /** Last accepted state object. Shown as live only while link is LIVE. */
  current: StateObject | null;
  currentAt: number | null;
  /** Last time anything arrived (event, heartbeat, even bad data). */
  lastRxAt: number | null;
  /** Last time the link confirmed `current`: a good object, or a heartbeat while LIVE. */
  lastGoodAt: number | null;
  /** The state before RESTARTING or STATE_DOWN, shown only with its age. */
  lastKnown: LastKnown | null;
  /**
   * True from the start and after the stream closes, until a state object
   * arrives. A heartbeat on a new stream can not prove what the state is.
   */
  needsResync: boolean;
  unsyncedSince: number;
  error: string | null;
  errorCount: number;
}

export type ClientEvent =
  | { type: 'state'; text: string; at: number }
  | { type: 'heartbeat'; at: number }
  | { type: 'closed'; at: number }
  | { type: 'tick'; at: number };

export function initialClient(at: number): ClientState {
  return {
    link: 'CONNECTING',
    startedAt: at,
    current: null,
    currentAt: null,
    lastRxAt: null,
    lastGoodAt: null,
    lastKnown: null,
    needsResync: true,
    unsyncedSince: at,
    error: null,
    errorCount: 0,
  };
}

const SERVICE_STATES: readonly WarningState[] = ['RESTARTING', 'STATE_DOWN'];

/** Rule 1, on the clock. Runs before every event, so no tick cadence is assumed. */
function applyClock(s: ClientState, at: number): ClientState {
  if (s.link === 'LOST') return s;
  const silent = at - (s.lastRxAt ?? s.startedAt) >= LINK_LOST_AFTER_MS;
  const unsynced = s.needsResync && at - s.unsyncedSince >= LINK_LOST_AFTER_MS;
  return silent || unsynced ? { ...s, link: 'LOST' } : s;
}

function fail(s: ClientState, at: number, error: string): ClientState {
  return { ...s, link: 'ERROR', lastRxAt: at, error, errorCount: s.errorCount + 1 };
}

function accept(s: ClientState, obj: StateObject, at: number): ClientState {
  const prev = s.current;
  let lastKnown = s.lastKnown;
  if (SERVICE_STATES.includes(obj.state)) {
    if (prev && !SERVICE_STATES.includes(prev.state)) {
      lastKnown = { state: prev.state, at: s.lastGoodAt ?? at };
    }
  } else {
    lastKnown = null;
  }
  return {
    ...s,
    link: 'LIVE',
    current: obj,
    currentAt: at,
    lastRxAt: at,
    lastGoodAt: at,
    lastKnown,
    needsResync: false,
    error: null,
  };
}

export function reduce(s0: ClientState, e: ClientEvent): ClientState {
  const s = applyClock(s0, e.at);
  switch (e.type) {
    case 'state': {
      const parsed = parseStateJson(e.text);
      if (!parsed.ok) return fail(s, e.at, parsed.error);
      const obj = parsed.value;
      const prev = s.current;
      if (prev?.boot_id === obj.boot_id && obj.seq < prev.seq) {
        return fail(s, e.at, `seq went backwards (${prev.seq} to ${obj.seq}) with the same boot_id`);
      }
      // An equal seq is a resend of the state we hold (for example after a
      // reconnect). It is accepted like any in-order object.
      return accept(s, obj, e.at);
    }
    case 'heartbeat': {
      const next = { ...s, lastRxAt: e.at };
      if (s.needsResync || !s.current) return next;
      if (s.link === 'LIVE') return { ...next, lastGoodAt: e.at };
      // LOST on a stream that never closed: no change can have been missed.
      if (s.link === 'LOST') return { ...next, link: 'LIVE', lastGoodAt: e.at };
      return next;
    }
    case 'closed':
      return s.needsResync ? s : { ...s, needsResync: true, unsyncedSince: e.at };
    case 'tick':
      return s;
    default: {
      const never: never = e;
      return never;
    }
  }
}

/** States that may be recalled on a link screen. A stale clear state is never shown. */
const RECALL_ON_LINK_SCREEN: readonly WarningState[] = ['SIREN', 'CLEARING'];

export type Screen =
  | {
      kind: 'link';
      link: 'CONNECTING' | 'LOST' | 'ERROR';
      /** Time since the link last gave a good state (or since start). */
      silentMs: number;
      error: string | null;
      /** Only SIREN or CLEARING, and only with its age. */
      lastAlert: { state: WarningState; ageMs: number } | null;
    }
  | {
      kind: 'state';
      obj: StateObject;
      /** Time in the current state, counted on from the last object. */
      sinceMs: number;
      lastKnown: { state: WarningState; ageMs: number } | null;
    };

/** What to show at client clock time `now`. Applies the 1,500 ms rule itself. */
export function screenOf(s0: ClientState, now: number): Screen {
  const s = reduce(s0, { type: 'tick', at: now });
  if (s.link === 'LIVE' && s.current && s.currentAt !== null) {
    return {
      kind: 'state',
      obj: s.current,
      sinceMs: s.current.since_ms + Math.max(0, now - s.currentAt),
      lastKnown: s.lastKnown
        ? { state: s.lastKnown.state, ageMs: Math.max(0, now - s.lastKnown.at) }
        : null,
    };
  }
  const link = s.link === 'LIVE' ? 'CONNECTING' : s.link;
  const cur = s.current;
  const lastAlert =
    link !== 'CONNECTING' && cur && s.lastGoodAt !== null && RECALL_ON_LINK_SCREEN.includes(cur.state)
      ? { state: cur.state, ageMs: Math.max(0, now - s.lastGoodAt) }
      : null;
  return {
    kind: 'link',
    link,
    silentMs: Math.max(0, now - (s.lastGoodAt ?? s.startedAt)),
    error: s.error,
    lastAlert,
  };
}
