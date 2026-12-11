/**
 * State protocol v1 (docs/STATE-PROTOCOL.md). The dash and the site are
 * read-only views of the state QNX decides. This file only checks and types
 * what arrives; it never invents a field.
 */

export const PROTOCOL_VERSION = 1;

export const WARNING_STATES = [
  'INCONCLUSIVE',
  'LISTENING',
  'SIREN',
  'CLEARING',
  'NO_SOUND',
  'HELD',
  'RESTARTING',
  'STATE_DOWN',
] as const;
export type WarningState = (typeof WARNING_STATES)[number];

export const PATTERNS = ['wail', 'yelp', 'hilo', 'none'] as const;
export type Pattern = (typeof PATTERNS)[number];

export const TRENDS = ['closer', 'passing', 'steady', 'unknown'] as const;
export type Trend = (typeof TRENDS)[number];

export const REFS = ['OK', 'LOST', 'NONE'] as const;
export type Ref = (typeof REFS)[number];

export const AIS = ['ON', 'OFF', 'OFFLINE'] as const;
export type Ai = (typeof AIS)[number];

export const SIDES = ['right', 'left'] as const;
export type Side = (typeof SIDES)[number];

export const SOURCES = ['LIVE', 'REPLAY', 'MIXED', 'NONE'] as const;
export type Source = (typeof SOURCES)[number];

export interface StateObject {
  v: typeof PROTOCOL_VERSION;
  seq: number;
  boot_id: string;
  state: WarningState;
  since_ms: number;
  age_ms: number;
  pattern: Pattern;
  trend: Trend;
  ref: Ref;
  ai: Ai;
  side: Side;
  source: Source;
  procs: Record<string, number>;
  qnx: string;
}

export type ParseResult =
  | { ok: true; value: StateObject }
  | { ok: false; error: string };

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === 'object' && x !== null && !Array.isArray(x);
}

function isCount(x: unknown): x is number {
  return typeof x === 'number' && Number.isSafeInteger(x) && x >= 0;
}

function oneOf<T extends string>(list: readonly T[], x: unknown): x is T {
  return typeof x === 'string' && (list as readonly string[]).includes(x);
}

/** Check one decoded value against protocol v1. Extra fields are ignored. */
export function parseStateObject(raw: unknown): ParseResult {
  if (!isRecord(raw)) return { ok: false, error: 'not a JSON object' };
  if (raw.v !== PROTOCOL_VERSION) {
    return { ok: false, error: `unknown protocol version ${JSON.stringify(raw.v)}` };
  }
  if (!isCount(raw.seq)) return { ok: false, error: 'seq is not a whole number' };
  if (typeof raw.boot_id !== 'string' || raw.boot_id === '') {
    return { ok: false, error: 'boot_id is missing' };
  }
  if (!oneOf(WARNING_STATES, raw.state)) {
    return { ok: false, error: `unknown state ${JSON.stringify(raw.state)}` };
  }
  if (!isCount(raw.since_ms)) return { ok: false, error: 'since_ms is not a whole number' };
  if (!isCount(raw.age_ms)) return { ok: false, error: 'age_ms is not a whole number' };
  if (!oneOf(PATTERNS, raw.pattern)) return { ok: false, error: 'unknown pattern' };
  if (!oneOf(TRENDS, raw.trend)) return { ok: false, error: 'unknown trend' };
  if (!oneOf(REFS, raw.ref)) return { ok: false, error: 'unknown ref' };
  if (!oneOf(AIS, raw.ai)) return { ok: false, error: 'unknown ai' };
  if (!oneOf(SIDES, raw.side)) return { ok: false, error: 'unknown side' };
  if (!oneOf(SOURCES, raw.source)) return { ok: false, error: 'unknown source' };
  if (!isRecord(raw.procs)) return { ok: false, error: 'procs is not an object' };
  const procs = Object.create(null) as Record<string, number>;
  for (const [name, pid] of Object.entries(raw.procs)) {
    if (!isCount(pid)) return { ok: false, error: `procs.${name} is not a process id` };
    procs[name] = pid;
  }
  if (typeof raw.qnx !== 'string') return { ok: false, error: 'qnx is missing' };
  return {
    ok: true,
    value: {
      v: PROTOCOL_VERSION,
      seq: raw.seq,
      boot_id: raw.boot_id,
      state: raw.state,
      since_ms: raw.since_ms,
      age_ms: raw.age_ms,
      pattern: raw.pattern,
      trend: raw.trend,
      ref: raw.ref,
      ai: raw.ai,
      side: raw.side,
      source: raw.source,
      procs,
      qnx: raw.qnx,
    },
  };
}

/** Parse one JSON text. Malformed JSON is an error, never a guess. */
export function parseStateJson(text: string): ParseResult {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { ok: false, error: 'malformed JSON' };
  }
  return parseStateObject(raw);
}
