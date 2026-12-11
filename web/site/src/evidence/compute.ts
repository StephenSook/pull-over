/**
 * Recounting published numbers in the browser, from committed files.
 *
 * The definitions are the ones in docs/PREREG.md. Two kinds of file can be
 * listed in public/evidence/manifest.json:
 *
 *   counted: a set of counted runs, one result row per run (counted.ts reads
 *     them). This is what the page shows today.
 *   logs: a per-block or per-clip log, in the shapes below. They are a
 *     PROPOSAL from the site side that the QNX side has not taken up, so the
 *     list is empty and nothing is drawn from it.
 *
 *   kind "blocks": one line per audio block the listener handled
 *     {"seq": 12, "stamp_ms": 768, "handled_ms": 790}
 *   kind "cases": one line per test clip
 *     {"clip": "a.wav", "label": "siren", "onset_block": 40, "warn_block": 44}
 *     {"clip": "b.wav", "label": "no-siren", "onset_block": null, "warn_block": null}
 */

/** docs/PREREG.md, Definitions. The block constants live in shared/blocks.ts. */
import { BLOCK_MS, LATE_AFTER_BLOCKS, LATE_AFTER_MS } from '../../../shared/blocks';
export { BLOCK_MS, LATE_AFTER_BLOCKS, LATE_AFTER_MS };
export const K_BLOCKS = 8;
/** Two-sided 95%. */
export const Z_95 = 1.959964;

export const LOG_KINDS = ['blocks', 'cases'] as const;
export type LogKind = (typeof LOG_KINDS)[number];

export interface ManifestLog {
  file: string;
  kind: LogKind;
  title: string;
  /** Where the run was made, for example the QNX and QEMU versions. Shown beside every number. */
  platform: string;
  /** Lower-case hex. When present, the page checks the file against it. */
  sha256?: string;
}

export interface Manifest {
  v: 1;
  logs: ManifestLog[];
  /** Counted sets, as written by scripts/sync-evidence.mjs. Checked by counted.ts. */
  counted: unknown[];
}

const FILE_NAME = /^[\w.-]+\.jsonl$/;

export function parseManifest(raw: unknown): Manifest | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const m = raw as { v?: unknown; logs?: unknown; counted?: unknown };
  if (m.v !== 1 || !Array.isArray(m.logs)) return null;
  const logs: ManifestLog[] = [];
  for (const e of m.logs as unknown[]) {
    if (typeof e !== 'object' || e === null) return null;
    const x = e as Record<string, unknown>;
    if (typeof x.file !== 'string' || !FILE_NAME.test(x.file)) return null;
    if (typeof x.kind !== 'string' || !(LOG_KINDS as readonly string[]).includes(x.kind)) return null;
    if (typeof x.title !== 'string' || x.title === '') return null;
    if (typeof x.platform !== 'string' || x.platform === '') return null;
    if (x.sha256 !== undefined && (typeof x.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(x.sha256))) return null;
    const log: ManifestLog = { file: x.file, kind: x.kind as LogKind, title: x.title, platform: x.platform };
    if (typeof x.sha256 === 'string') log.sha256 = x.sha256;
    logs.push(log);
  }
  if (m.counted !== undefined && !Array.isArray(m.counted)) return null;
  return { v: 1, logs, counted: (m.counted as unknown[] | undefined) ?? [] };
}

export type Counted<T> = { ok: true; value: T } | { ok: false; error: string };

function linesOf(text: string): Counted<{ n: number; row: Record<string, unknown> }[]> {
  const rows: { n: number; row: Record<string, unknown> }[] = [];
  const lines = text.split(/\r\n|\n|\r/);
  for (let i = 0; i < lines.length; i++) {
    const line = (lines[i] ?? '').trim();
    if (line === '') continue;
    let row: unknown;
    try {
      row = JSON.parse(line);
    } catch {
      return { ok: false, error: `line ${i + 1}: malformed JSON` };
    }
    if (typeof row !== 'object' || row === null || Array.isArray(row)) {
      return { ok: false, error: `line ${i + 1}: not an object` };
    }
    rows.push({ n: i + 1, row: row as Record<string, unknown> });
  }
  if (rows.length === 0) return { ok: false, error: 'the file has no lines' };
  return { ok: true, value: rows };
}

function isCount(x: unknown): x is number {
  return typeof x === 'number' && Number.isInteger(x) && x >= 0;
}
function isTime(x: unknown): x is number {
  return typeof x === 'number' && Number.isFinite(x) && x >= 0;
}

export interface BlockCounts {
  /** Blocks the listener handled. */
  blocks: number;
  /** Handled more than LATE_AFTER_MS after the stamp. */
  late: number;
  /** Gaps in the sequence numbers. */
  dropped: number;
}

export function countBlocks(text: string): Counted<BlockCounts> {
  const rows = linesOf(text);
  if (!rows.ok) return rows;
  let late = 0;
  let dropped = 0;
  let prev: number | null = null;
  for (const { n, row } of rows.value) {
    const { seq, stamp_ms: stamp, handled_ms: handled } = row;
    if (!isCount(seq)) return { ok: false, error: `line ${n}: seq is missing or not a count` };
    if (!isTime(stamp) || !isTime(handled)) return { ok: false, error: `line ${n}: stamp_ms or handled_ms is missing` };
    if (handled < stamp) return { ok: false, error: `line ${n}: handled before it was stamped` };
    if (prev !== null && seq <= prev) return { ok: false, error: `line ${n}: seq does not go up` };
    if (prev !== null) dropped += seq - prev - 1;
    if (handled - stamp > LATE_AFTER_MS) late += 1;
    prev = seq;
  }
  return { ok: true, value: { blocks: rows.value.length, late, dropped } };
}

export type CaseResult = 'hit' | 'miss' | 'false_alarm' | 'quiet';

/**
 * One clip against the PREREG definitions.
 * `quiet` is a no-siren clip with no warning: the correct result, and not a hit.
 */
export function judgeCase(label: 'siren' | 'no-siren', onset: number | null, warn: number | null): CaseResult {
  if (label === 'no-siren') return warn === null ? 'quiet' : 'false_alarm';
  if (warn === null || onset === null) return 'miss';
  if (warn < onset - K_BLOCKS) return 'false_alarm';
  return warn <= onset + K_BLOCKS ? 'hit' : 'miss';
}

export interface Interval {
  low: number;
  high: number;
}

/** Wilson score interval for k of n at 95%. Null when n is 0: no data is not 0%. */
export function wilson(k: number, n: number): Interval | null {
  if (!Number.isInteger(k) || !Number.isInteger(n) || n <= 0 || k < 0 || k > n) return null;
  const p = k / n;
  const z2 = Z_95 * Z_95;
  const denom = 1 + z2 / n;
  const centre = (p + z2 / (2 * n)) / denom;
  const half = (Z_95 * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / denom;
  // At the ends the bound is exactly 0 or 1; say so, without rounding dust.
  return { low: k === 0 ? 0 : Math.max(0, centre - half), high: k === n ? 1 : Math.min(1, centre + half) };
}

export function median(values: readonly number[]): number | null {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 === 1 ? s[mid]! : (s[mid - 1]! + s[mid]!) / 2;
}

export interface CaseCounts {
  sirenClips: number;
  noSirenClips: number;
  hits: number;
  misses: number;
  falseAlarms: number;
  /** Hits out of siren clips. */
  hitInterval: Interval | null;
  /** Onset to warning for the hits, in blocks. */
  medianLeadBlocks: number | null;
}

export function countCases(text: string): Counted<CaseCounts> {
  const rows = linesOf(text);
  if (!rows.ok) return rows;
  const c = { sirenClips: 0, noSirenClips: 0, hits: 0, misses: 0, falseAlarms: 0 };
  const leads: number[] = [];
  for (const { n, row } of rows.value) {
    const { label, onset_block: onset, warn_block: warn } = row;
    if (label !== 'siren' && label !== 'no-siren') return { ok: false, error: `line ${n}: label must be siren or no-siren` };
    if (onset !== null && !isCount(onset)) return { ok: false, error: `line ${n}: onset_block must be a count or null` };
    if (warn !== null && !isCount(warn)) return { ok: false, error: `line ${n}: warn_block must be a count or null` };
    if (label === 'siren' && onset === null) return { ok: false, error: `line ${n}: a siren clip needs onset_block` };
    if (label === 'no-siren' && onset !== null) return { ok: false, error: `line ${n}: a no-siren clip has no onset_block` };
    if (label === 'siren') c.sirenClips += 1;
    else c.noSirenClips += 1;
    const result = judgeCase(label, onset, warn);
    if (result === 'hit') {
      c.hits += 1;
      if (onset !== null && warn !== null) leads.push(warn - onset);
    } else if (result === 'miss') c.misses += 1;
    else if (result === 'false_alarm') c.falseAlarms += 1;
  }
  return { ok: true, value: { ...c, hitInterval: wilson(c.hits, c.sirenClips), medianLeadBlocks: median(leads) } };
}

/** Time spent in each state, from the runs of one state in a replay. */
export function timePerState(segments: readonly { state: string; startMs: number; endMs: number }[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const s of segments) out.set(s.state, (out.get(s.state) ?? 0) + (s.endMs - s.startMs));
  return out;
}

export function hex(bytes: ArrayBuffer): string {
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');
}

export function percent(x: number): string {
  return `${(x * 100).toFixed(1)}%`;
}
