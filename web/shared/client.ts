/**
 * Client rules from docs/STATE-PROTOCOL.md as one pure reducer.
 *
 * The transport feeds events in; `screenOf` says what to show at a given
 * moment. Nothing here touches the network or the clock, so every rule is
 * testable with plain numbers.
 */
import { parseStateJson, type Source, type StateObject, type WarningState } from './protocol';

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
  failed: boolean;
  error: string | null;
  errorCount: number;
}

export type ClientEvent =
  | { type: 'state'; text: string; at: number }
  | { type: 'heartbeat'; at: number }
  | { type: 'opened' | 'closed'; at: number }
  | { type: 'fault'; at: number; error: string }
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
    failed: false,
    error: null,
    errorCount: 0,
  };
}

const SERVICE_STATES: readonly WarningState[] = ['RESTARTING', 'STATE_DOWN'];

/** Rule 1, on the clock. Runs before every event, so no tick cadence is assumed. */
function applyClock(s: ClientState, at: number): ClientState {
  if (s.error !== null) return s;
  return at - (s.lastRxAt ?? s.startedAt) >= LINK_LOST_AFTER_MS
    ? { ...s, link: 'LOST' }
    : s;
}

function fail(s: ClientState, at: number, error: string): ClientState {
  return { ...s, link: 'ERROR', failed: true, lastRxAt: at, error, errorCount: s.errorCount + 1 };
}

function sameState(a: StateObject, b: StateObject): boolean {
  const { procs: aProcs, ...aFields } = a;
  const { procs: bProcs, ...bFields } = b;
  return JSON.stringify(aFields) === JSON.stringify(bFields)
    && Object.keys(aProcs).length === Object.keys(bProcs).length
    && Object.entries(aProcs).every(([key, pid]) => bProcs[key] === pid);
}

function accept(s: ClientState, obj: StateObject, at: number, duplicate: boolean): ClientState {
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
    currentAt: duplicate ? s.currentAt : at,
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
      if (s.failed) return s;
      const parsed = parseStateJson(e.text);
      if (!parsed.ok) return fail(s, e.at, parsed.error);
      const obj = parsed.value;
      const prev = s.current;
      if (prev?.boot_id === obj.boot_id && obj.seq < prev.seq) {
        return fail(s, e.at, `seq went backwards (${prev.seq} to ${obj.seq}) with the same boot_id`);
      }
      const duplicate = prev?.boot_id === obj.boot_id && prev.seq === obj.seq;
      if (duplicate && !sameState(prev, obj)) {
        return fail(s, e.at, 'The same seq has different state content.');
      }
      return accept(s, obj, e.at, duplicate);
    }
    case 'heartbeat':
      if (s.error !== null) return s;
      if (s.needsResync || !s.current) return { ...s, lastRxAt: e.at, link: 'CONNECTING' };
      return { ...s, lastRxAt: e.at, lastGoodAt: e.at, link: 'LIVE' };
    case 'opened':
      return { ...s, failed: false, needsResync: true };
    case 'closed':
      return { ...s, needsResync: true, link: s.link === 'LIVE' ? 'CONNECTING' : s.link };
    case 'fault':
      return fail(s, e.at, e.error);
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
      /** Time since the last message, including a heartbeat, or since start. */
      silentMs: number;
      error: string | null;
      /** Only SIREN or CLEARING, and only with its age. */
      lastAlert: { state: WarningState; ageMs: number; source: Source; qnx?: string } | null;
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
      ? { state: cur.state, ageMs: Math.max(0, now - s.lastGoodAt), source: cur.source, qnx: cur.qnx }
      : null;
  return {
    kind: 'link',
    link,
    silentMs: Math.max(0, now - (s.lastRxAt ?? s.startedAt)),
    error: s.error,
    lastAlert,
  };
}
