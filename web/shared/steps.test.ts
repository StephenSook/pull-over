import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { GOOD } from './fixtures';
import { isPlaceholder, parseReplay, parseReplayIndex } from './replay';
import { CUE_STEP_MS, cueAt, parseSteps, STEP_MS, StepPlayer, stateRuns, stepsFrom, TIME_FIELDS, type Step } from './steps';
import { MAX_FLASHES_PER_SECOND } from './view';

const line = (t_ms: number, over: Record<string, unknown> = {}): string => JSON.stringify({ ...GOOD, ...over, t_ms });
const frames = (lines: string[]) => {
  const p = parseReplay(lines.join('\n'));
  if (!p.ok) throw new Error(JSON.stringify(p.errors));
  return p.frames;
};

const REPO_ROOT = new URL('../../', import.meta.url);
const SRC_DIR = new URL('../site/replay-src/', import.meta.url);
const REPLAY_DIR = new URL('../site/public/evidence/replays/', import.meta.url);

describe('stepsFrom', () => {
  it('makes one step per change on screen, keeps order, and drops every time', () => {
    const r = stepsFrom(
      frames([
        line(0, { seq: 1, state: 'LISTENING', age_ms: 30 }),
        line(400, { seq: 2, state: 'LISTENING', age_ms: 50 }),
        line(800, { seq: 3, state: 'SIREN', age_ms: 40 }),
        line(1200, { seq: 4, state: 'SIREN', age_ms: 900 }),
      ]),
      [{ seq: 3, text: 'A siren.' }],
    );
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.steps.map((s) => [s.seq, s.state, s.sound, s.cue])).toEqual([
      [1, 'LISTENING', 'fresh', undefined],
      [3, 'SIREN', 'fresh', 'A siren.'],
      [4, 'SIREN', 'late', undefined],
    ]);
    for (const s of r.steps) for (const k of TIME_FIELDS) expect(k in s).toBe(false);
  });

  it('keeps the recorded source, so labels stay true', () => {
    const r = stepsFrom(frames([line(0, { seq: 1, source: 'MIXED' }), line(10, { seq: 2, source: 'REPLAY' })]));
    expect(r.ok && r.steps.map((s) => s.source)).toEqual(['MIXED', 'REPLAY']);
  });

  it('refuses a cue that does not start a step', () => {
    const r = stepsFrom(frames([line(0, { seq: 1 }), line(10, { seq: 2 })]), [{ seq: 2, text: 'x' }]);
    expect(r).toEqual({ ok: false, error: 'cue at seq 2 does not start a step' });
  });
});

describe('parseSteps', () => {
  const ok = stepsFrom(frames([line(0, { seq: 1 })]));
  const steps = ok.ok ? ok.steps : [];

  it('reads a good step file', () => {
    expect(parseSteps({ v: 1, steps })).toEqual({ ok: true, steps });
  });

  it('refuses any time field, any unknown field and any bad value', () => {
    for (const k of TIME_FIELDS) {
      expect(parseSteps({ v: 1, steps: [{ ...steps[0], [k]: 5 }] })).toMatchObject({ ok: false });
      expect(parseSteps({ v: 1, steps, [k]: 5 })).toMatchObject({ ok: false });
    }
    expect(parseSteps({ v: 1, steps: [{ ...steps[0], extra: 1 }] })).toMatchObject({ ok: false });
    expect(parseSteps({ v: 1, steps, extra: 1 })).toMatchObject({ ok: false });
    expect(parseSteps({ v: 1, steps: [{ ...steps[0], sound: 'old' }] })).toMatchObject({ ok: false });
    expect(parseSteps({ v: 1, steps: [{ ...steps[0], state: 'CLEAR' }] })).toMatchObject({ ok: false });
    expect(parseSteps({ v: 2, steps })).toMatchObject({ ok: false });
    expect(parseSteps({ v: 1, steps: [] })).toMatchObject({ ok: false });
  });
});

describe('StepPlayer', () => {
  const s = (state: Step['state'], cue?: string): Step => ({
    seq: 1, boot_id: 'b', state, pattern: 'none', trend: 'unknown', ref: 'OK', ai: 'ON', side: 'right',
    source: 'REPLAY', procs: {}, qnx: 'QNX', sound: 'fresh', ...(cue ? { cue } : {}),
  });
  const steps = [s('LISTENING', 'Start.'), s('SIREN'), s('CLEARING')];

  it('never changes step faster than the flash limit allows', () => {
    expect(1000 / Math.min(STEP_MS, CUE_STEP_MS)).toBeLessThan(MAX_FLASHES_PER_SECOND);
  });

  it('holds a captioned step longer, moves one step at a time, and stops at the end', () => {
    const p = new StepPlayer(steps);
    p.play(0);
    p.advance(STEP_MS);
    expect(p.index).toBe(0);
    p.advance(CUE_STEP_MS);
    expect(p.index).toBe(1);
    p.advance(CUE_STEP_MS + 100_000);
    expect(p.index).toBe(2);
    p.advance(CUE_STEP_MS + 100_000 + STEP_MS);
    expect(p.playing).toBe(false);
    expect(p.ended).toBe(true);
  });

  it('loops when asked, seeks, and finds the caption in force', () => {
    const p = new StepPlayer(steps);
    p.loop = true;
    p.seek(2);
    p.play(0);
    expect(p.index).toBe(0);
    p.seek(99);
    expect(p.index).toBe(2);
    expect(cueAt(steps, 2)).toBe('Start.');
    expect(stateRuns(steps)).toEqual([
      { state: 'LISTENING', steps: 1 },
      { state: 'SIREN', steps: 1 },
      { state: 'CLEARING', steps: 1 },
    ]);
  });
});

describe('the shipped step files', () => {
  const sources = readdirSync(SRC_DIR).filter((f) => f.endsWith('.json'));
  const index = parseReplayIndex(JSON.parse(readFileSync(new URL('index.json', REPLAY_DIR), 'utf8')));

  it('has a source for every real replay, and walks at least one', () => {
    expect(sources.length).toBeGreaterThan(0);
    for (const e of index!.replays.filter((x) => !isPlaceholder(x))) {
      expect(sources.some((f) => (JSON.parse(readFileSync(new URL(f, SRC_DIR), 'utf8')) as { out?: unknown }).out === e.file), e.file).toBe(true);
    }
  });

  for (const name of sources) {
    const src = JSON.parse(readFileSync(new URL(name, SRC_DIR), 'utf8')) as {
      source: string;
      sourceSha256: string;
      out: string;
      cues: { seq: number; text: string }[];
    };
    const outUrl = new URL(src.out, REPLAY_DIR);

    it(`${name}: the shipped steps are exactly the steps of the recorded source`, () => {
      // The recorded source lives in the repository's evidence folder. A missing source fails: never skip.
      const raw = readFileSync(new URL(src.source, REPO_ROOT));
      expect(createHash('sha256').update(raw).digest('hex')).toBe(src.sourceSha256);
      const parsed = parseReplay(raw.toString('utf8'));
      if (!parsed.ok) throw new Error(src.source);
      const made = stepsFrom(parsed.frames, src.cues);
      if (!made.ok) throw new Error(made.error);
      const text = `${JSON.stringify({ v: 1, steps: made.steps }, null, 2)}\n`;
      if (process.env.UPDATE_STEPS === '1') writeFileSync(outUrl, text);
      const shipped = readFileSync(outUrl, 'utf8');
      expect(shipped).toBe(text);
      expect(parseSteps(JSON.parse(shipped))).toMatchObject({ ok: true });
      for (const k of TIME_FIELDS) expect(shipped).not.toContain(`"${k}"`);
    });

    it(`${name}: the index matches the step file and the recording`, () => {
      const shipped = readFileSync(outUrl, 'utf8');
      const entry = index!.replays.find((e) => e.file === src.out);
      expect(entry?.sha256).toBe(createHash('sha256').update(shipped).digest('hex'));
      expect(entry?.recorded?.path).toBe(src.source);
      // The page shows the recorded file's own hash next to its link.
      expect(entry?.recorded?.sha256).toBe(src.sourceSha256);
    });
  }
});
