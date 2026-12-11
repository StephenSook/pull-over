/**
 * Replay files: one state object per line, each with an added `t_ms` field
 * (docs/STATE-PROTOCOL.md, "Replay files"). A replay is always shown with a
 * REPLAY label. A file with any bad line is refused whole: a partly parsed
 * run would be a different run.
 */
import { parseStateObject, type Source, type StateObject, type WarningState } from './protocol';

export interface ReplayFrame {
  t_ms: number;
  /** The recorded object with `source` set to REPLAY. */
  obj: StateObject;
  /** What `source` said when the run was recorded. */
  recordedSource: Source;
}

export interface ReplayError {
  line: number;
  error: string;
}

export type ReplayParse =
  | { ok: true; frames: ReplayFrame[]; durationMs: number }
  | { ok: false; errors: ReplayError[] };

export function parseReplay(text: string): ReplayParse {
  const frames: ReplayFrame[] = [];
  const errors: ReplayError[] = [];
  const lines = text.split(/\r\n|\n|\r/);
  let lastT = -1;
  lines.forEach((raw, i) => {
    const line = raw.trim();
    if (line === '') return;
    const n = i + 1;
    let decoded: unknown;
    try {
      decoded = JSON.parse(line);
    } catch {
      errors.push({ line: n, error: 'malformed JSON' });
      return;
    }
    const t = (decoded as { t_ms?: unknown } | null)?.t_ms;
    if (typeof t !== 'number' || !Number.isFinite(t) || t < 0) {
      errors.push({ line: n, error: 't_ms is missing or not a time' });
      return;
    }
    if (t < lastT) {
      errors.push({ line: n, error: 't_ms goes backwards' });
      return;
    }
    const parsed = parseStateObject(decoded);
    if (!parsed.ok) {
      errors.push({ line: n, error: parsed.error });
      return;
    }
    lastT = t;
    frames.push({
      t_ms: t,
      obj: { ...parsed.value, source: 'REPLAY' },
      recordedSource: parsed.value.source,
    });
  });
  if (errors.length > 0) return { ok: false, errors };
  if (frames.length === 0) return { ok: false, errors: [{ line: 0, error: 'the file holds no state objects' }] };
  return { ok: true, frames, durationMs: frames[frames.length - 1]!.t_ms };
}

/** Index of the frame in force at time `tMs`, or -1 before the first frame. */
export function frameIndexAt(frames: readonly ReplayFrame[], tMs: number): number {
  let lo = 0;
  let hi = frames.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (frames[mid]!.t_ms <= tMs) {
      found = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return found;
}

export interface Segment {
  state: WarningState;
  startMs: number;
  endMs: number;
}

/** Runs of one state, for the timeline. The last frame only marks the end. */
export function segmentsOf(frames: readonly ReplayFrame[]): Segment[] {
  const out: Segment[] = [];
  for (let i = 0; i < frames.length; i++) {
    const f = frames[i]!;
    const end = i + 1 < frames.length ? frames[i + 1]!.t_ms : f.t_ms;
    const last = out[out.length - 1];
    if (last?.state === f.obj.state) last.endMs = end;
    else if (end > f.t_ms) out.push({ state: f.obj.state, startMs: f.t_ms, endMs: end });
  }
  return out;
}

export type PlayerListener = (p: ReplayPlayer) => void;

/**
 * Plays frames against a clock you pass in, so tests need no timers.
 * Call `advance(nowMs)` from an animation frame or an interval.
 */
export class ReplayPlayer {
  readonly frames: readonly ReplayFrame[];
  readonly durationMs: number;
  playing = false;
  /** Position in the recording. */
  positionMs = 0;
  loop = false;
  private lastNow: number | null = null;
  private listeners = new Set<PlayerListener>();

  constructor(frames: readonly ReplayFrame[]) {
    this.frames = frames;
    this.durationMs = frames.length > 0 ? frames[frames.length - 1]!.t_ms : 0;
  }

  get ended(): boolean {
    return this.positionMs >= this.durationMs;
  }

  /** The frame in force now, or null before the first one. */
  get frame(): ReplayFrame | null {
    const i = frameIndexAt(this.frames, this.positionMs);
    return i === -1 ? null : this.frames[i]!;
  }

  /** Time in the current state at this position, counted on from the frame. */
  get sinceMs(): number {
    const f = this.frame;
    return f ? f.obj.since_ms + (this.positionMs - f.t_ms) : 0;
  }

  onChange(fn: PlayerListener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  play(nowMs: number): void {
    if (this.ended) this.positionMs = 0;
    this.playing = true;
    this.lastNow = nowMs;
    this.emit();
  }

  pause(): void {
    this.playing = false;
    this.lastNow = null;
    this.emit();
  }

  seek(tMs: number): void {
    this.positionMs = Math.min(Math.max(0, tMs), this.durationMs);
    this.emit();
  }

  advance(nowMs: number): void {
    if (!this.playing) return;
    const dt = this.lastNow === null ? 0 : Math.max(0, nowMs - this.lastNow);
    this.lastNow = nowMs;
    let next = this.positionMs + dt;
    if (next >= this.durationMs) {
      if (this.loop && this.durationMs > 0) next = next % this.durationMs;
      else {
        next = this.durationMs;
        this.playing = false;
        this.lastNow = null;
      }
    }
    this.positionMs = next;
    this.emit();
  }

  private emit(): void {
    for (const fn of this.listeners) fn(this);
  }
}

/** Where a real run's file came from in the repository. */
export interface ReplayRecorded {
  /** Full 40-character commit that holds the file. */
  commit: string;
  /** The file at that commit, from the repository root. */
  path: string;
  /** The run log of the same run, from the repository root. */
  log: string;
}

/** One entry of public/evidence/replays/index.json. */
export interface ReplayEntry {
  file: string;
  title: string;
  /** True for hand-made files. Shown on screen as "PLACEHOLDER, not a QNX run". */
  placeholder: boolean;
  /**
   * Where and how a real run was recorded, as a short label. Required unless
   * the entry is a placeholder, and shown on every replayed frame.
   */
  origin?: string;
  /** Lower-case hex SHA-256 of the file, so a page can check it. */
  sha256?: string;
  recorded?: ReplayRecorded;
  /** Short captions tied to recording time. They ship with the run, never with the code. */
  notes?: { t_ms: number; text: string }[];
  /** What is known to be wrong in the recording, said next to the file. */
  caveats?: string[];
}

export interface ReplayIndex {
  v: 1;
  replays: ReplayEntry[];
}

export const PLACEHOLDER_LABEL = 'PLACEHOLDER, not a QNX run';

/** A replay is a placeholder if the index says so or its name does. */
export function isPlaceholder(entry: Pick<ReplayEntry, 'file' | 'placeholder'>): boolean {
  return entry.placeholder || /placeholder/i.test(entry.file);
}

export function parseReplayIndex(raw: unknown): ReplayIndex | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const r = raw as { v?: unknown; replays?: unknown };
  if (r.v !== 1 || !Array.isArray(r.replays)) return null;
  const replays: ReplayEntry[] = [];
  for (const e of r.replays as unknown[]) {
    if (typeof e !== 'object' || e === null) return null;
    const x = e as Record<string, unknown>;
    if (typeof x.file !== 'string' || !/^[\w.-]+\.jsonl$/.test(x.file)) return null;
    if (typeof x.title !== 'string') return null;
    const notes: { t_ms: number; text: string }[] = [];
    if (Array.isArray(x.notes)) {
      for (const n of x.notes as unknown[]) {
        const y = n as { t_ms?: unknown; text?: unknown } | null;
        if (!y || typeof y.t_ms !== 'number' || typeof y.text !== 'string') return null;
        notes.push({ t_ms: y.t_ms, text: y.text });
      }
    }
    const entry: ReplayEntry = { file: x.file, title: x.title, placeholder: x.placeholder === true, notes };
    if (x.origin !== undefined) {
      if (typeof x.origin !== 'string' || x.origin.trim() === '') return null;
      entry.origin = x.origin;
    }
    // A real run is never shown without saying where it was recorded.
    if (!isPlaceholder(entry) && entry.origin === undefined) return null;
    if (x.sha256 !== undefined) {
      if (typeof x.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(x.sha256)) return null;
      entry.sha256 = x.sha256;
    }
    if (x.recorded !== undefined) {
      const rec = x.recorded as Record<string, unknown> | null;
      const isPath = (p: unknown): p is string => typeof p === 'string' && /^[\w-]+(\/[\w.-]+)+$/.test(p) && !p.includes('..');
      if (!rec || typeof rec.commit !== 'string' || !/^[0-9a-f]{40}$/.test(rec.commit)) return null;
      if (!isPath(rec.path) || !isPath(rec.log)) return null;
      entry.recorded = { commit: rec.commit, path: rec.path, log: rec.log };
    }
    if (x.caveats !== undefined) {
      if (!Array.isArray(x.caveats) || !(x.caveats as unknown[]).every((c) => typeof c === 'string' && c !== '')) return null;
      entry.caveats = x.caveats as string[];
    }
    replays.push(entry);
  }
  return { v: 1, replays };
}
