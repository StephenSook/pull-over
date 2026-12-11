/**
 * The counted runs on /evidence/. A counted set is a table of result rows,
 * one per run, copied from the repository's evidence folder without its
 * lead and block columns (they are times in blocks, taken on QNX under QEMU).
 * The page loads the copy, checks its hash, and recounts every total here,
 * in the browser. Outcomes only: hits, misses, false alarms, reference lost.
 */
import { wilson, type Interval } from './compute';

export interface CountedCase {
  id: string;
  label: string;
  /** Column that holds 1 (hit), 0 (miss) or n/a. */
  hit?: string;
  /** Column that holds 1 when the warning came too early, which counts as a false alarm. */
  early?: string;
  /** Column that holds the number of false alarms in the run. */
  falseAlarms?: string;
  /** Column that holds 1 when the run's log said the stereo reference was lost. */
  refLost?: string;
}

export interface CountedCondition {
  id: string;
  label: string;
  note: string;
  /** Case labels that differ in this condition, by case id (a case that ran without the stereo, say). */
  caseLabels?: Record<string, string>;
  /**
   * This condition uses no stereo reference, so none can be lost: a 0 in a
   * reference-lost column is shown as "not in use", never as "not lost". The
   * recount against the harness totals still reads the 0.
   */
  noReference?: boolean;
}

export const HEADLINE_METRICS = ['hits', 'falseAlarmRuns'] as const;
export type HeadlineMetric = (typeof HEADLINE_METRICS)[number];

export interface CountedHeadline {
  label: string;
  case: string;
  metric: HeadlineMetric;
  conditions: string[];
}

export interface CountedFile {
  file: string;
  sha256: string;
}

export interface CountedSource {
  /** Full commit that holds the source files. */
  commit: string;
  runs: string;
  runsSha256: string;
  summary: string;
  summarySha256: string;
  readme: string;
  rules: string;
}

export interface CountedSet {
  id: string;
  title: string;
  lede: string;
  platform: string;
  sound: string;
  runs: CountedFile;
  summary: CountedFile;
  source: CountedSource;
  /** Columns of the source that the copy leaves out. */
  dropped: string[];
  cases: CountedCase[];
  conditions: CountedCondition[];
  headlines: CountedHeadline[];
}

const HEX64 = /^[0-9a-f]{64}$/;
const HEX40 = /^[0-9a-f]{40}$/;
const COUNTED_FILE = /^counted\/[\w.-]+\.(csv|txt)$/;
const REPO_PATH = /^[\w-]+(\/[\w.-]+)+$/;
const COLUMN = /^[a-z][a-z0-9_]*$/;

function str(x: unknown): x is string {
  return typeof x === 'string' && x.trim() !== '';
}
function rec(x: unknown): x is Record<string, unknown> {
  return typeof x === 'object' && x !== null && !Array.isArray(x);
}
function file(x: unknown): CountedFile | null {
  if (!rec(x) || !str(x.file) || !COUNTED_FILE.test(x.file) || x.file.includes('..')) return null;
  if (!str(x.sha256) || !HEX64.test(x.sha256)) return null;
  return { file: x.file, sha256: x.sha256 };
}
function repoPath(x: unknown): x is string {
  return str(x) && REPO_PATH.test(x) && !x.includes('..');
}

/** Reads one counted set of the manifest. Anything missing or odd refuses the whole set. */
export function parseCountedSet(raw: unknown): CountedSet | null {
  if (!rec(raw)) return null;
  if (!str(raw.id) || !/^[\w-]+$/.test(raw.id)) return null;
  if (!str(raw.title) || !str(raw.lede) || !str(raw.platform) || !str(raw.sound)) return null;
  const runs = file(raw.runs);
  const summary = file(raw.summary);
  if (!runs || !summary) return null;
  const s = raw.source;
  if (!rec(s) || !str(s.commit) || !HEX40.test(s.commit)) return null;
  if (!repoPath(s.runs) || !repoPath(s.summary) || !repoPath(s.readme) || !repoPath(s.rules)) return null;
  if (!str(s.runsSha256) || !HEX64.test(s.runsSha256) || !str(s.summarySha256) || !HEX64.test(s.summarySha256)) return null;
  if (!Array.isArray(raw.dropped) || !(raw.dropped as unknown[]).every((c) => str(c) && COLUMN.test(c))) return null;
  if (!Array.isArray(raw.cases) || raw.cases.length === 0) return null;
  const cases: CountedCase[] = [];
  for (const c of raw.cases as unknown[]) {
    if (!rec(c) || !str(c.id) || !str(c.label)) return null;
    const one: CountedCase = { id: c.id, label: c.label };
    for (const k of ['hit', 'early', 'falseAlarms', 'refLost'] as const) {
      const col = c[k];
      if (col === undefined) continue;
      if (!str(col) || !COLUMN.test(col)) return null;
      one[k] = col;
    }
    if (one.hit === undefined && one.falseAlarms === undefined) return null;
    cases.push(one);
  }
  if (!Array.isArray(raw.conditions) || raw.conditions.length === 0) return null;
  const conditions: CountedCondition[] = [];
  for (const c of raw.conditions as unknown[]) {
    if (!rec(c) || !str(c.id) || !str(c.label) || typeof c.note !== 'string') return null;
    const cond: CountedCondition = { id: c.id, label: c.label, note: c.note };
    if (c.caseLabels !== undefined) {
      if (!rec(c.caseLabels)) return null;
      const labels: Record<string, string> = {};
      for (const [k, v] of Object.entries(c.caseLabels)) {
        if (!cases.some((x) => x.id === k) || !str(v)) return null;
        labels[k] = v;
      }
      cond.caseLabels = labels;
    }
    if (c.noReference !== undefined) {
      if (typeof c.noReference !== 'boolean') return null;
      cond.noReference = c.noReference;
    }
    conditions.push(cond);
  }
  const headlines: CountedHeadline[] = [];
  if (!Array.isArray(raw.headlines)) return null;
  for (const hd of raw.headlines as unknown[]) {
    if (!rec(hd) || !str(hd.label) || !str(hd.case)) return null;
    if (!(HEADLINE_METRICS as readonly unknown[]).includes(hd.metric)) return null;
    if (!Array.isArray(hd.conditions) || !(hd.conditions as unknown[]).every((c) => conditions.some((k) => k.id === c))) return null;
    const cs = cases.find((c) => c.id === hd.case);
    if (!cs) return null;
    if (hd.metric === 'hits' && cs.hit === undefined) return null;
    if (hd.metric === 'falseAlarmRuns' && cs.falseAlarms === undefined) return null;
    headlines.push({ label: hd.label, case: hd.case, metric: hd.metric as HeadlineMetric, conditions: hd.conditions as string[] });
  }
  return {
    id: raw.id,
    title: raw.title,
    lede: raw.lede,
    platform: raw.platform,
    sound: raw.sound,
    runs,
    summary,
    source: {
      commit: s.commit,
      runs: s.runs,
      runsSha256: s.runsSha256,
      summary: s.summary,
      summarySha256: s.summarySha256,
      readme: s.readme,
      rules: s.rules,
    },
    dropped: raw.dropped as string[],
    cases,
    conditions,
    headlines,
  };
}

/** The columns a set's copy holds: the run's name, then every column a case reads. */
export function keptColumns(cases: readonly CountedCase[]): string[] {
  const out = ['cond', 'run'];
  for (const c of cases) for (const k of ['hit', 'early', 'falseAlarms', 'refLost'] as const) if (c[k]) out.push(c[k]);
  return out;
}

/** Words that look like a time or a rate. No column of a shipped copy may carry one. */
const TIME_LIKE = /lead|late|block|dropped|_ms|_us|_ns|latency|jitter|age|since|stamp|utc|rate|per_/i;

export type Projected = { ok: true; text: string } | { ok: false; error: string };

/**
 * The copy of a source table: the kept columns, in the source's order, and
 * nothing else. A source column that is neither kept nor listed as dropped is
 * refused, so a new column is a decision, never a leak.
 */
export function projectRuns(sourceText: string, cases: readonly CountedCase[], dropped: readonly string[]): Projected {
  const lines = sourceText.split(/\r\n|\n|\r/).filter((l) => l.trim() !== '');
  const head = lines[0]?.split(',') ?? [];
  if (head.length === 0) return { ok: false, error: 'the source has no header' };
  const keep = keptColumns(cases);
  for (const k of keep) {
    if (!head.includes(k)) return { ok: false, error: `the source has no column ${k}` };
    if (TIME_LIKE.test(k)) return { ok: false, error: `column ${k} reads like a time and can not ship` };
  }
  for (const col of head) {
    if (!keep.includes(col) && !dropped.includes(col)) return { ok: false, error: `source column ${col} is neither kept nor dropped` };
  }
  if (new Set(head).size !== head.length) return { ok: false, error: 'the source names a column twice' };
  // The copy's columns are in the cases' order, whatever order the source has them in.
  const idx = keep.map((col) => head.indexOf(col));
  const out: string[] = [];
  for (const [n, line] of lines.entries()) {
    const cells = line.split(',');
    if (cells.length !== head.length) return { ok: false, error: `line ${n + 1}: ${cells.length} cells, the header has ${head.length}` };
    out.push(idx.map((i) => cells[i]).join(','));
  }
  return { ok: true, text: `${out.join('\n')}\n` };
}

/** The copy of a summary: each condition's totals for the kept columns only. Comment lines stay. */
export function projectSummary(sourceText: string, cases: readonly CountedCase[], dropped: readonly string[]): Projected {
  const keep = new Set(['runs', ...summaryKeys(cases)]);
  const out: string[] = [];
  for (const [n, raw] of sourceText.split(/\r\n|\n|\r/).entries()) {
    const line = raw.trimEnd();
    if (line === '') continue;
    if (line.startsWith('#')) {
      out.push(line);
      continue;
    }
    const m = /^([^:\s]+): (.*)$/.exec(line);
    if (!m) return { ok: false, error: `line ${n + 1}: not a totals line` };
    const fields = new Map<string, string>();
    for (const kv of m[2]!.split(/\s+/)) {
      const k = kv.split('=')[0] ?? '';
      if (fields.has(k)) return { ok: false, error: `line ${n + 1}: total ${k} is given twice` };
      if (keep.has(k)) fields.set(k, kv);
      else if (!dropped.includes(k)) return { ok: false, error: `line ${n + 1}: total ${k} is neither kept nor dropped` };
    }
    // Totals in the cases' order too.
    out.push(`${m[1]!}: ${[...keep].filter((k) => fields.has(k)).map((k) => fields.get(k)!).join(' ')}`);
  }
  return { ok: true, text: `${out.join('\n')}\n` };
}

/** The harness names a hit total with a plural: c1_hit sums to c1_hits. Other totals keep the column's name. */
function summaryKey(c: CountedCase, k: 'hit' | 'early' | 'falseAlarms' | 'refLost'): string | null {
  const col = c[k];
  if (!col) return null;
  return k === 'hit' ? `${col}s` : col;
}
function summaryKeys(cases: readonly CountedCase[]): string[] {
  const out: string[] = [];
  for (const c of cases) for (const k of ['hit', 'early', 'falseAlarms', 'refLost'] as const) {
    const key = summaryKey(c, k);
    if (key) out.push(key);
  }
  return out;
}

/** One case of one run. `null` is n/a: the case did not apply in that run. */
export interface CaseOutcome {
  case: string;
  hit: boolean | null;
  early: boolean | null;
  falseAlarms: number | null;
  refLost: boolean | null;
}

export interface CountedRun {
  cond: string;
  run: number;
  outcomes: CaseOutcome[];
}

export type CountedRuns = { ok: true; runs: CountedRun[] } | { ok: false; error: string };

function flag(cell: string | undefined): boolean | null | undefined {
  if (cell === '1') return true;
  if (cell === '0') return false;
  if (cell === 'n/a') return null;
  return undefined;
}

/** Reads a shipped copy. Any cell that is not 0, 1, a count or n/a refuses the whole file. */
export function parseCountedRuns(text: string, set: Pick<CountedSet, 'cases' | 'conditions'>): CountedRuns {
  const lines = text.split(/\r\n|\n|\r/).filter((l) => l.trim() !== '');
  const head = lines[0]?.split(',') ?? [];
  const want = keptColumns(set.cases);
  if (head.join(',') !== want.join(',')) return { ok: false, error: `the header is not ${want.join(',')}` };
  const runs: CountedRun[] = [];
  const seen = new Set<string>();
  for (const [i, line] of lines.slice(1).entries()) {
    const n = i + 2;
    const cells = line.split(',');
    if (cells.length !== head.length) return { ok: false, error: `line ${n}: wrong number of cells` };
    const row = Object.fromEntries(head.map((k, j) => [k, cells[j]!]));
    const cond = row.cond ?? '';
    if (!set.conditions.some((c) => c.id === cond)) return { ok: false, error: `line ${n}: unknown condition ${cond}` };
    const run = Number(row.run);
    if (!Number.isInteger(run) || run < 1) return { ok: false, error: `line ${n}: run is not a number` };
    if (seen.has(`${cond}\u0000${run}`)) return { ok: false, error: `line ${n}: ${cond} run ${run} is listed twice` };
    seen.add(`${cond}\u0000${run}`);
    const outcomes: CaseOutcome[] = [];
    for (const c of set.cases) {
      const o: CaseOutcome = { case: c.id, hit: null, early: null, falseAlarms: null, refLost: null };
      for (const k of ['hit', 'early', 'refLost'] as const) {
        const col = c[k];
        if (!col) continue;
        const v = flag(row[col]);
        if (v === undefined) return { ok: false, error: `line ${n}: ${col} must be 0, 1 or n/a` };
        o[k] = v;
      }
      if (c.falseAlarms) {
        const cell = row[c.falseAlarms] ?? '';
        if (cell !== 'n/a') {
          if (!/^\d+$/.test(cell)) return { ok: false, error: `line ${n}: ${c.falseAlarms} must be a count or n/a` };
          o.falseAlarms = Number(cell);
        }
      }
      outcomes.push(o);
    }
    runs.push({ cond, run, outcomes });
  }
  if (runs.length === 0) return { ok: false, error: 'the file has no runs' };
  return { ok: true, runs };
}

/** A k of n, with n the runs where the case applied. */
export interface Tally {
  k: number;
  n: number;
}

export interface CaseTotals {
  case: string;
  /** Runs with a hit, out of runs where the case applied. Null when the case counts no hits. */
  hits: Tally | null;
  early: Tally | null;
  /** All false alarms, over the runs where the case applied. */
  falseAlarms: { count: number; runsWithOne: number; n: number } | null;
  refLost: Tally | null;
}

export function totalsFor(runs: readonly CountedRun[], cases: readonly CountedCase[], conds: readonly string[]): CaseTotals[] {
  const rows = runs.filter((r) => conds.includes(r.cond));
  return cases.map((c) => {
    const mine = rows.map((r) => r.outcomes.find((o) => o.case === c.id)!);
    const tally = (k: 'hit' | 'early' | 'refLost'): Tally | null => {
      if (!c[k]) return null;
      const applied = mine.filter((o) => o[k] !== null);
      return { k: applied.filter((o) => o[k] === true).length, n: applied.length };
    };
    let falseAlarms: CaseTotals['falseAlarms'] = null;
    if (c.falseAlarms) {
      const applied = mine.filter((o) => o.falseAlarms !== null);
      falseAlarms = {
        count: applied.reduce((a, o) => a + (o.falseAlarms ?? 0), 0),
        runsWithOne: applied.filter((o) => (o.falseAlarms ?? 0) > 0).length,
        n: applied.length,
      };
    }
    return { case: c.id, hits: tally('hit'), early: tally('early'), falseAlarms, refLost: tally('refLost') };
  });
}

/** The harness's own totals, from the shipped summary copy: condition, then total name, then number. */
export function parseSummary(text: string): Map<string, Map<string, number>> | null {
  const out = new Map<string, Map<string, number>>();
  for (const raw of text.split(/\r\n|\n|\r/)) {
    const line = raw.trim();
    if (line === '' || line.startsWith('#')) continue;
    const m = /^([^:\s]+): (.*)$/.exec(line);
    if (!m) return null;
    const fields = new Map<string, number>();
    for (const kv of m[2]!.split(/\s+/)) {
      const [k, v] = kv.split('=');
      if (!k || v === undefined || !/^\d+$/.test(v)) return null;
      // A total given twice, or a condition listed twice, is refused: the later one would win unseen.
      if (fields.has(k)) return null;
      fields.set(k, Number(v));
    }
    if (out.has(m[1]!)) return null;
    out.set(m[1]!, fields);
  }
  return out.size === 0 ? null : out;
}

export interface RecountLine {
  cond: string;
  /** Every total of this condition that the browser counted differently from the harness. Empty means they agree. */
  differs: string[];
  /** Totals compared. Zero means nothing was checked, which is not agreement. */
  compared: number;
}

/**
 * This page's totals against the harness's. The harness prints 0 where a case
 * did not apply (n/a), so an n/a counts as 0 on both sides here.
 */
export function compareWithSummary(
  runs: readonly CountedRun[],
  set: Pick<CountedSet, 'cases' | 'conditions'>,
  summary: Map<string, Map<string, number>>,
): RecountLine[] {
  return set.conditions.map((cond) => {
    const theirs = summary.get(cond.id);
    const mine = totalsFor(runs, set.cases, [cond.id]);
    const differs: string[] = [];
    let compared = 0;
    const check = (key: string | null, value: number | undefined): void => {
      if (key === null || value === undefined) return;
      compared += 1;
      if (theirs?.get(key) !== value) differs.push(key);
    };
    const n = runs.filter((r) => r.cond === cond.id).length;
    check('runs', n);
    set.cases.forEach((c, i) => {
      const t = mine[i]!;
      check(summaryKey(c, 'hit'), t.hits?.k);
      check(summaryKey(c, 'early'), t.early?.k);
      check(summaryKey(c, 'falseAlarms'), t.falseAlarms?.count);
      check(summaryKey(c, 'refLost'), t.refLost?.k);
    });
    if (!theirs) differs.push('missing from the summary');
    return { cond: cond.id, differs, compared };
  });
}

export interface HeadlineNumber {
  label: string;
  k: number;
  n: number;
  interval: Interval | null;
  /** For false alarms: how many there were in all. */
  count: number | null;
  metric: HeadlineMetric;
}

/** A headline is a k of n over named conditions, with its Wilson 95% interval. */
export function headlineOf(h: CountedHeadline, runs: readonly CountedRun[], cases: readonly CountedCase[]): HeadlineNumber | null {
  const t = totalsFor(runs, cases, h.conditions).find((x) => x.case === h.case);
  if (!t) return null;
  if (h.metric === 'hits') {
    if (!t.hits) return null;
    return { label: h.label, k: t.hits.k, n: t.hits.n, interval: wilson(t.hits.k, t.hits.n), count: null, metric: h.metric };
  }
  if (!t.falseAlarms) return null;
  const f = t.falseAlarms;
  return { label: h.label, k: f.runsWithOne, n: f.n, interval: wilson(f.runsWithOne, f.n), count: f.count, metric: h.metric };
}
