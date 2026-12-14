/**
 * The public replay, step by step. A recorded stream carries times taken on
 * QNX under QEMU (t_ms, since_ms, age_ms); on a public page they would read
 * as QNX timing. So the site ships steps: one per change that shows on the
 * screen, in order, with the sound age reduced to "fresh" or "late" and no
 * time at all. Steps are made from the recorded file by `stepsFrom`, and a
 * test checks the shipped file is exactly that.
 */
import {
  parseStateObject,
  type Ai,
  type Pattern,
  type Ref,
  type Side,
  type Source,
  type StateObject,
  type Trend,
  type WarningState,
} from './protocol';
import type { ReplayFrame } from './replay';
import { soundWord } from './view';

export type Sound = 'fresh' | 'late';

export interface Step {
  /** The first recorded object of this step. */
  seq: number;
  boot_id: string;
  state: WarningState;
  pattern: Pattern;
  trend: Trend;
  ref: Ref;
  ai: Ai;
  side: Side;
  /** What `source` said when the run was recorded. */
  source: Source;
  procs: Record<string, number>;
  qnx: string;
  sound: Sound;
  /** A caption that starts at this step. */
  cue?: string;
}

export interface Cue {
  seq: number;
  text: string;
}

/** Fields a step file may never carry: they are times. */
export const TIME_FIELDS = ['t_ms', 'since_ms', 'age_ms', 'recv_utc'] as const;

function stepOf(f: ReplayFrame): Step {
  const o = f.obj;
  return {
    seq: o.seq,
    boot_id: o.boot_id,
    state: o.state,
    pattern: o.pattern,
    trend: o.trend,
    ref: o.ref,
    ai: o.ai,
    side: o.side,
    source: f.recordedSource,
    procs: { ...o.procs },
    qnx: o.qnx,
    sound: soundWord(o.age_ms),
  };
}

/** What a viewer can see change: two frames with the same key are one step. */
function keyOf(s: Step): string {
  return JSON.stringify([s.state, s.pattern, s.trend, s.ref, s.ai, s.side, s.source, s.sound, s.procs, s.boot_id, s.qnx]);
}

export type StepsResult = { ok: true; steps: Step[] } | { ok: false; error: string };

/** One step per change on screen. Each cue must name the first seq of a step. */
export function stepsFrom(frames: readonly ReplayFrame[], cues: readonly Cue[] = []): StepsResult {
  const steps: Step[] = [];
  let lastKey = '';
  for (const f of frames) {
    const s = stepOf(f);
    const k = keyOf(s);
    if (k !== lastKey) steps.push(s);
    lastKey = k;
  }
  for (const c of cues) {
    const step = steps.find((s) => s.seq === c.seq);
    if (!step) return { ok: false, error: `cue at seq ${c.seq} does not start a step` };
    if (step.cue !== undefined) return { ok: false, error: `two cues at seq ${c.seq}` };
    step.cue = c.text;
  }
  return { ok: true, steps };
}

const STEP_KEYS = new Set(['seq', 'boot_id', 'state', 'pattern', 'trend', 'ref', 'ai', 'side', 'source', 'procs', 'qnx', 'sound', 'cue']);

/** Reads a step file. Refuses any time field, any unknown field and any bad value. */
export function parseSteps(raw: unknown): StepsResult {
  if (typeof raw !== 'object' || raw === null) return { ok: false, error: 'not an object' };
  for (const k of Object.keys(raw)) {
    if ((TIME_FIELDS as readonly string[]).includes(k)) return { ok: false, error: `has a time field (${k})` };
    if (k !== 'v' && k !== 'steps') return { ok: false, error: `unknown field ${k}` };
  }
  const r = raw as { v?: unknown; steps?: unknown };
  if (r.v !== 1) return { ok: false, error: 'unsupported v' };
  if (!Array.isArray(r.steps) || r.steps.length === 0) return { ok: false, error: 'no steps' };
  const steps: Step[] = [];
  for (const [i, item] of (r.steps as unknown[]).entries()) {
    if (typeof item !== 'object' || item === null) return { ok: false, error: `step ${i + 1}: not an object` };
    const x = item as Record<string, unknown>;
    for (const k of Object.keys(x)) {
      if ((TIME_FIELDS as readonly string[]).includes(k)) return { ok: false, error: `step ${i + 1}: has a time field (${k})` };
      if (!STEP_KEYS.has(k)) return { ok: false, error: `step ${i + 1}: unknown field ${k}` };
    }
    if (x.sound !== 'fresh' && x.sound !== 'late') return { ok: false, error: `step ${i + 1}: sound must be fresh or late` };
    if (x.cue !== undefined && (typeof x.cue !== 'string' || x.cue === '')) return { ok: false, error: `step ${i + 1}: bad cue` };
    // The state fields are checked by the protocol parser, with the times set to zero.
    const checked = parseStateObject({ ...x, v: 1, since_ms: 0, age_ms: 0, sound: undefined, cue: undefined });
    if (!checked.ok) return { ok: false, error: `step ${i + 1}: ${checked.error}` };
    const o = checked.value;
    const step: Step = {
      seq: o.seq,
      boot_id: o.boot_id,
      state: o.state,
      pattern: o.pattern,
      trend: o.trend,
      ref: o.ref,
      ai: o.ai,
      side: o.side,
      source: o.source,
      procs: { ...o.procs },
      qnx: o.qnx,
      sound: x.sound,
    };
    if (typeof x.cue === 'string') step.cue = x.cue;
    steps.push(step);
  }
  return { ok: true, steps };
}

/** A state object for the view. Its times are zero and are never shown in a replay. */
export function stepObject(s: Step): StateObject {
  return {
    v: 1,
    seq: s.seq,
    boot_id: s.boot_id,
    state: s.state,
    since_ms: 0,
    age_ms: 0,
    pattern: s.pattern,
    trend: s.trend,
    ref: s.ref,
    ai: s.ai,
    side: s.side,
    source: 'REPLAY',
    procs: { ...s.procs },
    qnx: s.qnx,
  };
}

/** Runs of one state, counted in steps, for the timeline and the counts. */
export function stateRuns(steps: readonly Step[]): { state: WarningState; steps: number }[] {
  const runs: { state: WarningState; steps: number }[] = [];
  for (const s of steps) {
    const last = runs[runs.length - 1];
    if (last?.state === s.state) last.steps += 1;
    else runs.push({ state: s.state, steps: 1 });
  }
  return runs;
}

/** The caption in force at a step: the latest cue at or before it. */
export function cueAt(steps: readonly Step[], index: number): string {
  for (let i = Math.min(index, steps.length - 1); i >= 0; i--) {
    const c = steps[i]!.cue;
    if (c !== undefined) return c;
  }
  return '';
}

/** The index of the step that starts at `seq`, or -1. Chapters and posters name a step this way. */
export function indexOfSeq(steps: readonly Step[], seq: number): number {
  return steps.findIndex((s) => s.seq === seq);
}

/**
 * How long a step stays on screen when playing. Steps change at most once in
 * STEP_MS, far below the 3 per second limit; a step that starts a caption
 * stays longer so the caption can be read. These are display pacing, not
 * recorded times.
 */
export const STEP_MS = 1400;
export const CUE_STEP_MS = 3200;

export type StepListener = (p: StepPlayer) => void;

/** Plays steps against a clock you pass in, so tests need no timers. */
export class StepPlayer {
  readonly steps: readonly Step[];
  index = 0;
  playing = false;
  loop = false;
  private elapsed = 0;
  private lastNow: number | null = null;
  private listeners = new Set<StepListener>();

  constructor(steps: readonly Step[]) {
    this.steps = steps;
  }

  get step(): Step {
    return this.steps[this.index]!;
  }

  get ended(): boolean {
    return this.index === this.steps.length - 1 && !this.playing;
  }

  dwellMs(i: number): number {
    return this.steps[i]?.cue !== undefined ? CUE_STEP_MS : STEP_MS;
  }

  onChange(fn: StepListener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  play(nowMs: number): void {
    if (this.index === this.steps.length - 1) this.index = 0;
    this.playing = true;
    this.elapsed = 0;
    this.lastNow = nowMs;
    this.emit();
  }

  pause(): void {
    this.playing = false;
    this.lastNow = null;
    this.emit();
  }

  seek(i: number): void {
    this.index = Math.min(Math.max(0, Math.round(i)), this.steps.length - 1);
    this.elapsed = 0;
    this.emit();
  }

  advance(nowMs: number): void {
    if (!this.playing) return;
    this.elapsed += this.lastNow === null ? 0 : Math.max(0, nowMs - this.lastNow);
    this.lastNow = nowMs;
    // One step per call at most, so a long gap between calls never skips steps unseen.
    if (this.elapsed < this.dwellMs(this.index)) return;
    this.elapsed = 0;
    if (this.index < this.steps.length - 1) this.index += 1;
    else if (this.loop) this.index = 0;
    else {
      this.playing = false;
      this.lastNow = null;
    }
    this.emit();
  }

  private emit(): void {
    for (const fn of this.listeners) fn(this);
  }
}
