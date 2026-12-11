/**
 * The counted runs on /evidence/: the shipped copies are exactly the source
 * files in the repository without their time columns, the manifest's hashes
 * are the hashes of those copies, and the page's recount agrees with the
 * harness's own totals. A missing source fails: never skip.
 */
import { createHash } from 'node:crypto';
import { readFileSync, statSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { marksOf, totalsWords } from '../pages/evidence';
import { parseManifest, wilson } from './compute';
import {
  compareWithSummary,
  headlineOf,
  keptColumns,
  parseCountedRuns,
  parseCountedSet,
  parseSummary,
  projectRuns,
  projectSummary,
  totalsFor,
} from './counted';

const REPO_ROOT = new URL('../../../../', import.meta.url);
const PUBLIC = new URL('../../public/evidence/', import.meta.url);
const sha = (buf: Buffer | string): string => createHash('sha256').update(buf).digest('hex');

interface SourceSet {
  id: string;
  drop: string[];
  source: { runs: string; runsSha256: string; summary: string; summarySha256: string; commit: string; readme: string; rules: string };
}
const input = JSON.parse(readFileSync(new URL('../../evidence-src/counted.json', import.meta.url), 'utf8')) as { sets: SourceSet[] };
const manifest = parseManifest(JSON.parse(readFileSync(new URL('manifest.json', PUBLIC), 'utf8')));
const sets = (manifest?.counted ?? []).map((raw) => parseCountedSet(raw));

describe('the counted sets in the manifest', () => {
  it('lists at least one set, and every set parses', () => {
    expect(manifest).not.toBeNull();
    expect(sets.length).toBeGreaterThan(0);
    expect(sets.length).toBe(input.sets.length);
    for (const s of sets) expect(s).not.toBeNull();
  });

  for (const src of input.sets) {
    const set = sets.find((s) => s?.id === src.id)!;

    it(`${src.id}: the shipped copies are the source files without the dropped columns`, () => {
      // The sources live in the repository's evidence folder, at the hashes the input pins.
      const runsSrc = readFileSync(new URL(src.source.runs, REPO_ROOT));
      const summarySrc = readFileSync(new URL(src.source.summary, REPO_ROOT));
      expect(sha(runsSrc)).toBe(src.source.runsSha256);
      expect(sha(summarySrc)).toBe(src.source.summarySha256);
      const runs = projectRuns(runsSrc.toString('utf8'), set.cases, src.drop);
      const summary = projectSummary(summarySrc.toString('utf8'), set.cases, src.drop);
      if (!runs.ok) throw new Error(runs.error);
      if (!summary.ok) throw new Error(summary.error);
      const shippedRuns = readFileSync(new URL(set.runs.file, PUBLIC), 'utf8');
      const shippedSummary = readFileSync(new URL(set.summary.file, PUBLIC), 'utf8');
      expect(shippedRuns).toBe(runs.text);
      expect(shippedSummary).toBe(summary.text);
      expect(set.runs.sha256).toBe(sha(shippedRuns));
      expect(set.summary.sha256).toBe(sha(shippedSummary));
      expect(set.source).toEqual(src.source);
      expect(set.dropped).toEqual(src.drop);
    });

    it(`${src.id}: no time, lead or block column ships`, () => {
      const head = readFileSync(new URL(set.runs.file, PUBLIC), 'utf8').split('\n')[0]!;
      expect(head).toBe(keptColumns(set.cases).join(','));
      const shipped = head + readFileSync(new URL(set.summary.file, PUBLIC), 'utf8').replace(/^#.*$/gm, '');
      for (const word of ['lead', 'late', 'blocks', 'dropped', '_ms', 'latency', 'jitter']) expect(shipped, word).not.toContain(word);
    });

    it(`${src.id}: every run is there once, and the recount agrees with the harness totals`, () => {
      const parsed = parseCountedRuns(readFileSync(new URL(set.runs.file, PUBLIC), 'utf8'), set);
      if (!parsed.ok) throw new Error(parsed.error);
      const summary = parseSummary(readFileSync(new URL(set.summary.file, PUBLIC), 'utf8'));
      expect(summary).not.toBeNull();
      const lines = compareWithSummary(parsed.runs, set, summary!);
      expect(lines.length).toBe(set.conditions.length);
      for (const l of lines) {
        expect(l.differs, l.cond).toEqual([]);
        // A comparison of nothing is not agreement.
        expect(l.compared, l.cond).toBeGreaterThanOrEqual(1 + set.cases.length);
      }
      // Every condition has the same number of runs, and there are no strays.
      const perCond = set.conditions.map((c) => parsed.runs.filter((r) => r.cond === c.id).length);
      expect(new Set(perCond).size).toBe(1);
      expect(perCond[0]! * set.conditions.length).toBe(parsed.runs.length);
    });

    it(`${src.id}: every headline is a k of n with its interval`, () => {
      const parsed = parseCountedRuns(readFileSync(new URL(set.runs.file, PUBLIC), 'utf8'), set);
      if (!parsed.ok) throw new Error(parsed.error);
      expect(set.headlines.length).toBeGreaterThan(0);
      for (const h of set.headlines) {
        const n = headlineOf(h, parsed.runs, set.cases);
        expect(n, h.label).not.toBeNull();
        expect(n!.n, h.label).toBeGreaterThan(0);
        expect(n!.interval).toEqual(wilson(n!.k, n!.n));
      }
    });
  }
});

describe('the PREREG set, against numbers recounted here from the source file', () => {
  const set = sets.find((s) => s?.id === 'prereg')!;
  const rows = readFileSync(new URL('evidence/prereg/runs.csv', REPO_ROOT), 'utf8').trim().split('\n').slice(1).map((l) => l.split(','));
  const parsed = parseCountedRuns(readFileSync(new URL(set.runs.file, PUBLIC), 'utf8'), set);
  if (!parsed.ok) throw new Error(parsed.error);

  it('holds 25 runs: 5 conditions, 5 runs each', () => {
    expect(rows.length).toBe(25);
    expect(parsed.runs.length).toBe(rows.length);
    expect(set.conditions.length).toBe(5);
  });

  it('counts the same hits and false alarms as a plain count of the source columns', () => {
    // Source columns: cond,run,c1_hit,c1_early,c1_lead,c2_false_alarms,c3_hit,...
    const of = (cond: string) => rows.filter((r) => r[0] === cond);
    for (const cond of set.conditions) {
      const t = totalsFor(parsed.runs, set.cases, [cond.id]);
      expect(t[0]!.hits!.k, cond.id).toBe(of(cond.id).filter((r) => r[2] === '1').length);
      expect(t[1]!.falseAlarms!.count, cond.id).toBe(of(cond.id).reduce((a, r) => a + Number(r[5]), 0));
      expect(t[2]!.hits!.k, cond.id).toBe(of(cond.id).filter((r) => r[6] === '1').length);
    }
  });

  it('treats n/a as not applying, never as a miss', () => {
    const kill = totalsFor(parsed.runs, set.cases, ['stereo-kill']);
    expect(kill[3]!.hits).toEqual({ k: 0, n: 0 });
    expect(kill[3]!.refLost).toEqual({ k: 0, n: 0 });
  });
});

describe('reading a copy', () => {
  const set = sets[0]!;
  const good = readFileSync(new URL(set.runs.file, PUBLIC), 'utf8');
  const raw = (): Record<string, unknown> => (JSON.parse(readFileSync(new URL('manifest.json', PUBLIC), 'utf8')) as { counted: Record<string, unknown>[] }).counted[0]!;

  it('refuses a changed header, a stray condition, a doubled run and a bad cell', () => {
    expect(parseCountedRuns(good.replace('c1_hit', 'c1_lead'), set)).toMatchObject({ ok: false });
    expect(parseCountedRuns(good.replace('normal,1,', 'other,1,'), set)).toMatchObject({ ok: false });
    expect(parseCountedRuns(good.replace('normal,2,', 'normal,1,'), set)).toMatchObject({ ok: false });
    expect(parseCountedRuns(good.replace('normal,1,1,', 'normal,1,yes,'), set)).toMatchObject({ ok: false });
    expect(parseCountedRuns(`${good.split('\n')[0]!}\n`, set)).toMatchObject({ ok: false });
  });

  it('a changed copy no longer agrees with the harness totals', () => {
    const tampered = parseCountedRuns(good.replace('normal,4,1,0,0,0,', 'normal,4,1,0,0,1,'), set);
    if (!tampered.ok) throw new Error(tampered.error);
    const summary = parseSummary(readFileSync(new URL(set.summary.file, PUBLIC), 'utf8'))!;
    const normal = compareWithSummary(tampered.runs, set, summary).find((l) => l.cond === 'normal')!;
    expect(normal.differs).toEqual(['c3_hits']);
  });

  it('refuses a source column nobody decided about, and a column that reads like a time', () => {
    const src = 'cond,run,c1_hit,new_thing\nnormal,1,1,7\n';
    const cases = [{ id: 'c1', label: 'x', hit: 'c1_hit' }];
    expect(projectRuns(src, cases, [])).toEqual({ ok: false, error: 'source column new_thing is neither kept nor dropped' });
    expect(projectRuns(src, cases, ['new_thing'])).toEqual({ ok: true, text: 'cond,run,c1_hit\nnormal,1,1\n' });
    expect(projectRuns('cond,run,c1_lead\nnormal,1,5\n', [{ id: 'c1', label: 'x', hit: 'c1_lead' }], [])).toMatchObject({ ok: false });
  });

  it('writes the copy in the cases\' order, whatever order the source has its columns in', () => {
    const cases = [{ id: 'c1', label: 'x', hit: 'c1_hit', early: 'c1_early' }];
    const a = projectRuns('cond,run,c1_hit,c1_early\nnormal,1,1,0\n', cases, []);
    const b = projectRuns('c1_early,run,cond,c1_hit\n0,1,normal,1\n', cases, []);
    expect(a).toEqual({ ok: true, text: 'cond,run,c1_hit,c1_early\nnormal,1,1,0\n' });
    expect(b).toEqual(a);
    // And the reader takes what the writer makes.
    expect(parseCountedRuns(b.ok ? b.text : '', { cases, conditions: [{ id: 'normal', label: 'n', note: '' }] })).toMatchObject({ ok: true });
    expect(projectRuns('cond,run,c1_hit,c1_hit,c1_early\nnormal,1,1,1,0\n', cases, [])).toMatchObject({ ok: false });
    expect(projectSummary('normal: c1_early=0 runs=1 c1_hits=1\n', cases, [])).toEqual({ ok: true, text: 'normal: runs=1 c1_hits=1 c1_early=0\n' });
  });

  it('refuses totals given twice, in the copy and in the source', () => {
    expect(parseSummary('normal: runs=5 c3_hits=999 c3_hits=3\n')).toBeNull();
    expect(parseSummary('normal: runs=5 c3_hits=3\nnormal: runs=5 c3_hits=4\n')).toBeNull();
    expect(parseSummary('normal: runs=5 c3_hits=3\n')?.get('normal')?.get('c3_hits')).toBe(3);
    expect(projectSummary('normal: runs=5 c1_hits=5 c1_hits=4\n', [{ id: 'c1', label: 'x', hit: 'c1_hit' }], [])).toMatchObject({ ok: false });
  });

  it('a condition with no reference in use says so, and a case that ran differently has its own name', () => {
    const off = set.conditions.find((c) => c.id === 'REFGATE=0')!;
    const kill = set.conditions.find((c) => c.id === 'stereo-kill')!;
    expect(off.noReference).toBe(true);
    expect(kill.caseLabels?.c3).toMatch(/no stereo/);
    const c4 = { id: 'c4', label: 'x', hit: 'c4_hit', refLost: 'c4_ref_lost' };
    const o = { case: 'c4', hit: true, early: null, falseAlarms: null, refLost: false };
    expect(marksOf(c4, o, true).map((m) => m.word)).toEqual(['HIT', 'NO REF IN USE']);
    expect(marksOf(c4, o).map((m) => m.word)).toEqual(['HIT', 'REF NOT LOST']);
    expect(marksOf(c4, { ...o, refLost: true }, true).map((m) => m.word)).toEqual(['HIT', 'REF LOST']);
    expect(marksOf(c4, { ...o, hit: null, refLost: null }).map((m) => m.word)).toEqual(['N/A']);
    // The totals line agrees with the tiles: "no reference in use" only while no run recorded a loss.
    const t = { case: 'c4', hits: { k: 5, n: 5 }, early: null, falseAlarms: null, refLost: { k: 0, n: 5 } };
    expect(totalsWords(t, true)).toBe('5 of 5 hit, no reference in use');
    expect(totalsWords(t)).toBe('5 of 5 hit, reference lost in 0 of 5');
    expect(totalsWords({ ...t, refLost: { k: 1, n: 5 } }, true)).toBe('5 of 5 hit, reference lost in 1 of 5');
    expect(totalsWords({ ...t, hits: { k: 0, n: 0 }, refLost: { k: 0, n: 0 } })).toBe('n/a');
    const one = raw();
    expect(parseCountedSet({ ...one, conditions: [{ id: 'x', label: 'x', note: '', caseLabels: { nope: 'y' } }], headlines: [] })).toBeNull();
    expect(parseCountedSet({ ...one, conditions: [{ id: 'x', label: 'x', note: '', noReference: 'yes' }], headlines: [] })).toBeNull();
  });

  it('refuses a manifest entry with a path outside counted/, a short hash or an unknown headline', () => {
    const raw = JSON.parse(readFileSync(new URL('manifest.json', PUBLIC), 'utf8')) as { counted: Record<string, unknown>[] };
    const one = raw.counted[0]!;
    expect(parseCountedSet(one)).not.toBeNull();
    expect(parseCountedSet({ ...one, runs: { file: '../x.csv', sha256: 'a'.repeat(64) } })).toBeNull();
    expect(parseCountedSet({ ...one, runs: { file: 'counted/x.csv', sha256: 'abc' } })).toBeNull();
    expect(parseCountedSet({ ...one, headlines: [{ label: 'x', case: 'nope', metric: 'hits', conditions: [] }] })).toBeNull();
    expect(parseCountedSet({ ...one, source: { ...(one.source as object), commit: 'main' } })).toBeNull();
  });

  it('the shipped files exist and are not empty', () => {
    for (const s of sets) {
      expect(statSync(new URL(s!.runs.file, PUBLIC)).size).toBeGreaterThan(100);
      expect(statSync(new URL(s!.summary.file, PUBLIC)).size).toBeGreaterThan(100);
    }
  });
});
