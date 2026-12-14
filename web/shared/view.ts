/**
 * Turns a Screen into the words and shapes the driver sees. State is never
 * shown by colour alone: every screen has a word, a shape and a tone.
 */
import { LATE_AFTER_MS } from './blocks';
import type { Screen } from './client';
import type { Source, WarningState } from './protocol';
import { PLACEHOLDER_LABEL } from './replay';

/**
 * A replay shows how fresh the sound was as a word, never as a time: times on
 * a recording were taken on QNX under QEMU, and on a public page they would
 * read as QNX timing. The rule is the late-block rule (2 block periods).
 */
export const SOUND_LATE_AFTER_MS = LATE_AFTER_MS;

export function soundWord(ageMs: number): 'fresh' | 'late' {
  return ageMs <= SOUND_LATE_AFTER_MS ? 'fresh' : 'late';
}

export type Tone = 'calm' | 'alert' | 'caution' | 'fault' | 'link';
export type Shape =
  | 'ring'
  | 'arrow-right'
  | 'arrow-left'
  | 'fade'
  | 'diamond'
  | 'mute'
  | 'hold'
  | 'restart'
  | 'down'
  | 'unlink'
  | 'error'
  | 'dots';

export interface Fact {
  k: string;
  v: string;
}

export interface DashView {
  /** Changes when the screen means something new. Used for announcements. */
  key: string;
  tone: Tone;
  shape: Shape;
  word: string;
  /** The one thing to do, for SIREN. */
  action: string | null;
  line: string;
  /** An older state, always with its age. */
  recall: string | null;
  /** Source labels. Shown on every frame that has them. */
  labels: string[];
  notices: string[];
  facts: Fact[];
  details: Fact[];
  alert: boolean;
}

/**
 * The alert frame steps once per period. Rule 3 allows at most 3 flashes per
 * second; this is one per second.
 */
export const ALERT_PULSE_MS = 1000;
export const MAX_FLASHES_PER_SECOND = 3;

export const AI_OFFLINE_NOTICE = 'AI check offline. The audio detector runs without it';
export const REF_LOST_NOTICE = 'Stereo reference lost. Using unfiltered input';

export function fmtAge(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const s = ms / 1000;
  if (s < 10) return `${s.toFixed(1)} s`;
  if (s < 60) return `${Math.floor(s)} s`;
  const m = Math.floor(s / 60);
  return `${m} min ${Math.floor(s - m * 60)} s`;
}

const STATE_WORD: Record<WarningState, string> = {
  INCONCLUSIVE: 'NOT SURE',
  LISTENING: 'LISTENING',
  SIREN: 'SIREN',
  CLEARING: 'CLEARING',
  NO_SOUND: 'NO SOUND',
  HELD: 'HELD',
  RESTARTING: 'RESTARTING',
  STATE_DOWN: 'STATE SERVICE DOWN',
};

export function wordOf(state: WarningState): string {
  return STATE_WORD[state];
}

const PATTERN_WORD = { wail: 'Wail', yelp: 'Yelp', hilo: 'Hi-lo', none: '' } as const;
const TREND_WORD = { closer: 'Getting closer', passing: 'Passing', steady: 'Steady', unknown: '' } as const;

export interface ViewOptions {
  /** The replay being shown is a hand-made placeholder. */
  placeholder?: boolean;
  /** What `source` said when a replayed run was recorded. */
  recordedSource?: Source;
  /** Where a real replay was recorded. Shown next to REPLAY on every frame. */
  origin?: string;
  /** A recording is being played: show freshness as words, no time readings. */
  replay?: boolean;
  /** In a replay, the freshness the recording had (a step carries it as a word). */
  sound?: 'fresh' | 'late';
}

function labelsOf(source: Source, opts: ViewOptions, qnx?: string): string[] {
  const labels: string[] = [];
  if (source === 'REPLAY') {
    labels.push(
      opts.recordedSource === 'MIXED'
        ? 'REPLAY, song mixed in software'
        : opts.recordedSource === 'NONE'
          ? 'REPLAY, no input'
          : 'REPLAY',
    );
    if (opts.origin) labels.push(opts.origin);
  } else if (source === 'MIXED') {
    labels.push('MIXED, song mixed in software');
  } else if (source === 'NONE') {
    labels.push('No input');
  } else if (!opts.placeholder && !opts.replay) {
    // LIVE: the car's own microphone, on every live frame and on a recalled live alert. Never
    // on a recording being played (a replay's frames say REPLAY) or on a placeholder.
    labels.push('LIVE');
  }
  if (qnx === 'MOCK BRIDGE, not QNX') labels.push('MOCK');
  if (opts.placeholder) labels.push(PLACEHOLDER_LABEL);
  return labels;
}

function recallLine(lk: { state: WarningState; ageMs: number } | null): string {
  return lk ? `Last state: ${wordOf(lk.state)}, ${fmtAge(lk.ageMs)} ago.` : 'Last state not known.';
}

export function viewOf(screen: Screen, opts: ViewOptions = {}): DashView {
  if (screen.kind === 'link') {
    const recall = screen.lastAlert
      ? `Last heard: ${wordOf(screen.lastAlert.state)}, ${fmtAge(screen.lastAlert.ageMs)} ago.`
      : null;
    const labels = screen.lastAlert
      ? labelsOf(screen.lastAlert.source, opts, screen.lastAlert.qnx)
      : opts.placeholder ? [PLACEHOLDER_LABEL] : [];
    if (screen.link === 'CONNECTING') {
      return {
        key: 'CONNECTING',
        tone: 'link',
        shape: 'dots',
        word: 'CONNECTING',
        action: null,
        line: 'Looking for the car.',
        recall: null,
        labels,
        notices: [],
        facts: [],
        details: [],
        alert: false,
      };
    }
    if (screen.link === 'ERROR') {
      return {
        key: 'LINK_ERROR',
        tone: 'link',
        shape: 'error',
        word: 'LINK ERROR',
        action: null,
        line: 'Bad data from the car. This screen can not warn you now.',
        recall,
        labels,
        notices: [],
        facts: [],
        details: screen.error ? [{ k: 'Error', v: screen.error }] : [],
        alert: false,
      };
    }
    return {
      key: 'LINK_LOST',
      tone: 'link',
      shape: 'unlink',
      word: 'LINK LOST',
      action: null,
      line: `No data for ${fmtAge(screen.silentMs)}. This screen can not warn you now.`,
      recall,
      labels,
      notices: [],
      facts: [],
      details: [],
      alert: false,
    };
  }

  const { obj } = screen;
  const notices: string[] = [];
  if (obj.ai === 'OFFLINE') notices.push(AI_OFFLINE_NOTICE);
  if (obj.ref === 'LOST') notices.push(REF_LOST_NOTICE);

  const replay = opts.replay === true;
  const facts: Fact[] = [
    replay ? { k: 'Sound', v: opts.sound ?? soundWord(obj.age_ms) } : { k: 'Sound age', v: fmtAge(obj.age_ms) },
    { k: 'AI check', v: obj.ai },
    { k: 'Stereo ref', v: obj.ref },
  ];
  const details: Fact[] = [
    { k: 'State', v: obj.state },
    { k: 'In this state', v: replay ? 'shown live only' : fmtAge(screen.sinceMs) },
    { k: 'Seq', v: String(obj.seq) },
    { k: 'Boot', v: obj.boot_id },
    { k: 'Source', v: obj.source },
    { k: 'System', v: obj.qnx },
    ...Object.entries(obj.procs).map(([name, pid]) => ({ k: `pid ${name}`, v: String(pid) })),
  ];

  const base = {
    labels: labelsOf(obj.source, opts, obj.qnx),
    notices,
    facts,
    details,
    action: null as string | null,
    recall: null as string | null,
    alert: false,
  };

  switch (obj.state) {
    case 'SIREN': {
      const extra = [PATTERN_WORD[obj.pattern], TREND_WORD[obj.trend]].filter((x) => x !== '').join('. ');
      return {
        ...base,
        key: `SIREN:${obj.side}`,
        tone: 'alert',
        shape: obj.side === 'left' ? 'arrow-left' : 'arrow-right',
        word: 'SIREN',
        action: `PULL OVER ${obj.side.toUpperCase()}`,
        line: extra === '' ? 'Siren detected.' : `${extra}.`,
        alert: true,
      };
    }
    case 'LISTENING':
      return { ...base, key: 'LISTENING', tone: 'calm', shape: 'ring', word: 'LISTENING', line: 'No siren warning.' };
    case 'CLEARING':
      return {
        ...base,
        key: 'CLEARING',
        tone: 'caution',
        shape: 'fade',
        word: 'CLEARING',
        line: 'Siren fading. Keep looking.',
      };
    case 'INCONCLUSIVE':
      return {
        ...base,
        key: 'INCONCLUSIVE',
        tone: 'caution',
        shape: 'diamond',
        word: 'NOT SURE',
        line: 'The sound is not clear. Look around.',
      };
    case 'NO_SOUND':
      return {
        ...base,
        key: 'NO_SOUND',
        tone: 'fault',
        shape: 'mute',
        word: 'NO SOUND',
        line: 'The mic hears nothing. No warnings now.',
      };
    case 'HELD':
      return {
        ...base,
        key: 'HELD',
        tone: 'fault',
        shape: 'hold',
        word: 'HELD',
        line: replay
          ? `The listener is not answering. Sound is ${opts.sound ?? soundWord(obj.age_ms)}.`
          : `The listener is not answering. Last sound ${fmtAge(obj.age_ms)} ago.`,
      };
    case 'RESTARTING':
      return {
        ...base,
        key: 'RESTARTING',
        tone: 'fault',
        shape: 'restart',
        word: 'RESTARTING',
        line: 'The listener is coming back.',
        recall: recallLine(screen.lastKnown),
      };
    case 'STATE_DOWN':
      return {
        ...base,
        key: 'STATE_DOWN',
        tone: 'fault',
        shape: 'down',
        word: 'STATE SERVICE DOWN',
        line: 'No warnings on this screen now.',
        recall: recallLine(screen.lastKnown),
      };
    default: {
      const never: never = obj.state;
      return never;
    }
  }
}

/** One sentence for screen readers when the screen changes meaning. */
export function announcementOf(v: DashView): string {
  return [v.word, v.action, v.line, v.recall, ...v.notices].filter(Boolean).join('. ').replace(/\.\./g, '.');
}
