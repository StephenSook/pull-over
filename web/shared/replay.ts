/**
 * Recorded replay files: one state object per line, each with an added `t_ms`
 * field (docs/STATE-PROTOCOL.md, "Replay files"). The site does not ship them:
 * it ships steps made from them (shared/steps.ts), with no recorded times. A
 * file with any bad line is refused whole: a partly parsed run would be a
 * different run. The replay list (index.json) is also read here.
 */
import { parseStateObject, type Source, type StateObject } from './protocol';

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

/** Where a real run's file came from in the repository. */
export interface ReplayRecorded {
  /** Full 40-character commit that holds the file. */
  commit: string;
  /** The file at that commit, from the repository root. */
  path: string;
  /** The run log of the same run, from the repository root. */
  log: string;
  /**
   * Lower-case hex SHA-256 of the recorded file at `path`. The site does not
   * ship that file (it holds times), so a page shows this hash next to the
   * link, and a test checks it against the file in the repository.
   */
  sha256?: string;
}

/** One entry of public/evidence/replays/index.json. `file` is a step file. */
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
  /** What is known to be wrong in the recording, said next to the file. */
  caveats?: string[];
  /**
   * The step a page shows before anyone presses Play, as the `seq` that starts
   * it. It is a place in the recording, not a time.
   */
  poster?: number;
  /** Jumps to named steps of the recording, each by the `seq` that starts it. */
  chapters?: ReplayChapter[];
}

export interface ReplayChapter {
  label: string;
  seq: number;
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
    if (typeof x.file !== 'string' || !/^[\w-]+(\.[\w-]+)*\.steps\.json$/.test(x.file)) return null;
    if (typeof x.title !== 'string') return null;
    // Captions live in the step file, as steps: a list of timed notes would publish recorded times.
    if (x.notes !== undefined) return null;
    const entry: ReplayEntry = { file: x.file, title: x.title, placeholder: x.placeholder === true };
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
      if (rec.sha256 !== undefined) {
        if (typeof rec.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(rec.sha256)) return null;
        entry.recorded.sha256 = rec.sha256;
      }
    }
    if (x.caveats !== undefined) {
      if (!Array.isArray(x.caveats) || !(x.caveats as unknown[]).every((c) => typeof c === 'string' && c !== '')) return null;
      entry.caveats = x.caveats as string[];
    }
    const isSeq = (n: unknown): n is number => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;
    if (x.poster !== undefined) {
      if (!isSeq(x.poster)) return null;
      entry.poster = x.poster;
    }
    if (x.chapters !== undefined) {
      if (!Array.isArray(x.chapters)) return null;
      const chapters: ReplayChapter[] = [];
      for (const c of x.chapters as unknown[]) {
        const ch = c as { label?: unknown; seq?: unknown } | null;
        if (!ch || typeof ch.label !== 'string' || ch.label.trim() === '' || !isSeq(ch.seq)) return null;
        // A chapter is a label and a place. Anything else (a time, say) is refused.
        if (Object.keys(ch).some((k) => k !== 'label' && k !== 'seq')) return null;
        // Chapters run in the recording's order: a later chapter is a later step.
        const last = chapters[chapters.length - 1];
        if (last && ch.seq <= last.seq) return null;
        chapters.push({ label: ch.label, seq: ch.seq });
      }
      entry.chapters = chapters;
    }
    replays.push(entry);
  }
  return { v: 1, replays };
}
