import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { GOOD } from './fixtures';
import { isPlaceholder, parseReplay, parseReplayIndex } from './replay';
import { cueAt, indexOfSeq, parseSteps, type Step } from './steps';

const line = (t_ms: number, over: Record<string, unknown> = {}): string =>
  JSON.stringify({ ...GOOD, ...over, t_ms });

const REPLAY_DIR = new URL('../site/public/evidence/replays/', import.meta.url);

describe('parseReplay (recorded files, used to make steps)', () => {
  it('parses lines and forces source to REPLAY, keeping what was recorded', () => {
    const r = parseReplay([line(0, { source: 'LIVE' }), line(500, { source: 'MIXED', seq: GOOD.seq + 1 })].join('\n'));
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.frames.map((f) => f.obj.source)).toEqual(['REPLAY', 'REPLAY']);
    expect(r.frames.map((f) => f.recordedSource)).toEqual(['LIVE', 'MIXED']);
    expect(r.durationMs).toBe(500);
  });

  it('skips blank lines and accepts a final newline', () => {
    const r = parseReplay(`${line(0)}\n\n${line(10)}\n`);
    expect(r.ok && r.frames.length).toBe(2);
  });

  it('refuses the whole file when any line is bad, and names the line', () => {
    const r = parseReplay([line(0), '{broken', line(20, { state: 'CLEAR' }), JSON.stringify(GOOD)].join('\n'));
    expect(r).toEqual({
      ok: false,
      errors: [
        { line: 2, error: 'malformed JSON' },
        { line: 3, error: 'unknown state "CLEAR"' },
        { line: 4, error: 't_ms is missing or not a time' },
      ],
    });
  });

  it('refuses time that goes backwards', () => {
    const r = parseReplay([line(100), line(50)].join('\n'));
    expect(r).toEqual({ ok: false, errors: [{ line: 2, error: 't_ms goes backwards' }] });
  });

  it('refuses an empty file', () => {
    expect(parseReplay('\n').ok).toBe(false);
  });
});

describe('the replay index and the shipped step files', () => {
  const index = parseReplayIndex(JSON.parse(readFileSync(new URL('index.json', REPLAY_DIR), 'utf8')));
  const stepsOf = (file: string): Step[] => {
    const r = parseSteps(JSON.parse(readFileSync(new URL(file, REPLAY_DIR), 'utf8')));
    if (!r.ok) throw new Error(`${file}: ${r.error}`);
    return r.steps;
  };
  const real = () => index!.replays.filter((e) => !isPlaceholder(e));

  it('parses the shipped index, and every listed step file', () => {
    expect(index).not.toBeNull();
    expect(index!.replays.length).toBeGreaterThan(0);
    for (const entry of index!.replays) expect(stepsOf(entry.file).length, entry.file).toBeGreaterThan(0);
  });

  it('a file named PLACEHOLDER is a placeholder even if the index forgets to say so', () => {
    expect(isPlaceholder({ file: 'PLACEHOLDER-drive.steps.json', placeholder: false })).toBe(true);
    expect(isPlaceholder({ file: 'run-01.steps.json', placeholder: false })).toBe(false);
    expect(isPlaceholder({ file: 'run-01.steps.json', placeholder: true })).toBe(true);
  });

  it('the home page and the dash play a real QNX run first', () => {
    const first = index!.replays[0]!;
    expect(isPlaceholder(first)).toBe(false);
    expect(first.origin).toMatch(/QNX/);
    expect(first.origin).toMatch(/not a live mic/);
    expect(first.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(first.recorded?.commit).toMatch(/^[0-9a-f]{40}$/);
  });

  it('the first replay opens on a SIREN step and has chapters that land on what they name', () => {
    const first = index!.replays[0]!;
    const steps = stepsOf(first.file);
    // The poster is what a visitor sees before pressing Play: never NO SOUND.
    expect(first.poster).toBeDefined();
    expect(steps[indexOfSeq(steps, first.poster!)]?.state).toBe('SIREN');
    expect(first.chapters?.length).toBe(3);
    for (const c of first.chapters!) {
      const step = steps[indexOfSeq(steps, c.seq)];
      expect(step, c.label).toBeDefined();
      if (/siren/i.test(c.label)) expect(step!.state, c.label).toBe('SIREN');
      if (/kill the stereo|stereo gone/i.test(c.label)) {
        expect(step!.ref, c.label).toBe('LOST');
        // The stream itself says the stereo's process is gone at this step.
        expect(step!.procs.tunes, c.label).toBe(0);
      }
    }
    // Before the kill the stereo is running and its reference is there.
    const under = steps[indexOfSeq(steps, first.chapters![0]!.seq)]!;
    expect(under.ref).toBe('OK');
    expect(under.procs.tunes).toBeGreaterThan(0);
  });

  it('the frames beside the bench results on the home page sit under the chapter they show', () => {
    const first = index!.replays[0]!;
    const steps = stepsOf(first.file);
    const home = readFileSync(new URL('../site/index.html', import.meta.url), 'utf8');
    // data-chapter="0" is beside "Siren under a song": a SIREN step with the stereo alive.
    // data-chapter="2" is beside "Stereo killed": a SIREN step with the stereo's process gone.
    const placed = home
      .split('<li class="moment">')
      .slice(1)
      .map((block) => [/<h3 class="display display--l">([^<]+)<\/h3>/.exec(block)?.[1] ?? '', /data-chapter="(\d)"/.exec(block)?.[1]] as const)
      .filter((p): p is readonly [string, string] => p[1] !== undefined)
      .map((p) => [p[0], Number(p[1])] as const);
    expect(placed.map((p) => p[0])).toEqual(['Siren under a song', 'Stereo killed']);
    const under = steps[indexOfSeq(steps, first.chapters![placed[0]![1]]!.seq)]!;
    const killed = steps[indexOfSeq(steps, first.chapters![placed[1]![1]]!.seq)]!;
    expect([under.state, under.ref, under.procs.tunes! > 0]).toEqual(['SIREN', 'OK', true]);
    expect([killed.state, killed.ref, killed.procs.tunes]).toEqual(['SIREN', 'LOST', 0]);
  });

  it('refuses a chapter or a poster that is not a label and a place', () => {
    const base = { file: 'x.steps.json', title: 'x', placeholder: true };
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, poster: 5, chapters: [{ label: 'A', seq: 5 }] }] })?.replays[0]).toMatchObject({
      poster: 5,
      chapters: [{ label: 'A', seq: 5 }],
    });
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, poster: -1 }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, chapters: [{ label: '', seq: 5 }] }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, chapters: [{ label: 'A', seq: 5, t_ms: 100 }] }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, chapters: 'x' }] })).toBeNull();
    // Out of order, or the same step twice: refused, so a frame can not sit under the wrong heading.
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, chapters: [{ label: 'B', seq: 9 }, { label: 'A', seq: 5 }] }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...base, chapters: [{ label: 'A', seq: 5 }, { label: 'B', seq: 5 }] }] })).toBeNull();
  });

  it('every real replay is one QNX boot, in recorded order', () => {
    for (const entry of real()) {
      const steps = stepsOf(entry.file);
      expect(new Set(steps.map((s) => s.boot_id)).size, entry.file).toBe(1);
      for (const s of steps) expect(s.qnx, entry.file).toMatch(/^QNX /);
      const seqs = steps.map((s) => s.seq);
      expect([...seqs].sort((a, b) => a - b), entry.file).toEqual(seqs);
    }
  });

  it('captions never call the recorded sound live, and never say LOST before the stream does', () => {
    for (const entry of real()) {
      const steps = stepsOf(entry.file);
      const firstLost = steps.findIndex((s) => s.ref === 'LOST');
      expect(steps.some((s) => s.cue), entry.file).toBe(true);
      steps.forEach((s, i) => {
        if (!s.cue) return;
        expect(s.cue, s.cue).not.toMatch(/\blive\b/i);
        if (firstLost === -1 || i < firstLost) expect(s.cue, s.cue).not.toMatch(/\blost\b/i);
        // The cabin is a software mix, the siren a recorded clip: never a microphone hearing a room.
        expect(s.cue, s.cue).not.toMatch(/microphone hears|hears it|real siren|real ambulance/i);
        expect(s.cue, s.cue).not.toMatch(/our own (music|songs?)/i);
      });
    }
  });

  it('says what is known to be wrong in a real recording, next to the file', () => {
    for (const entry of real()) {
      const steps = stepsOf(entry.file);
      // A step recorded as LIVE with nothing connected is explained, and its caption says no input.
      if (steps.some((s) => s.source === 'LIVE')) {
        expect(entry.caveats?.some((c) => c.includes('LIVE')), entry.file).toBe(true);
      }
      steps.forEach((s, i) => {
        if (s.source === 'LIVE') expect(cueAt(steps, i), `seq ${s.seq}`).toMatch(/no input/i);
      });
    }
  });

  it('keeps where a run was recorded, and refuses a real run that does not say', () => {
    const entry = {
      file: 'run-01.steps.json',
      title: 'Run 1',
      placeholder: false,
      origin: 'QNX 8.0 in QEMU. Recorded sound, not a live mic',
      sha256: 'a'.repeat(64),
      recorded: { commit: 'b'.repeat(40), path: 'evidence/replays/run.jsonl', log: 'evidence/target/run.log' },
    };
    expect(parseReplayIndex({ v: 1, replays: [entry] })?.replays[0]).toMatchObject(entry);
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, caveats: ['A known defect.'] }] })?.replays[0]?.caveats).toEqual([
      'A known defect.',
    ]);
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, caveats: [3] }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, origin: '' }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, origin: undefined }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, sha256: 'xyz' }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, recorded: { ...entry.recorded, commit: 'main' } }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, recorded: { ...entry.recorded, sha256: 'c'.repeat(64) } }] })?.replays[0]?.recorded?.sha256).toBe('c'.repeat(64));
    expect(parseReplayIndex({ v: 1, replays: [{ ...entry, recorded: { ...entry.recorded, sha256: 'short' } }] })).toBeNull();
    // A placeholder needs no origin: it is labelled as a placeholder instead.
    expect(parseReplayIndex({ v: 1, replays: [{ file: 'PLACEHOLDER-x.steps.json', title: 'x', placeholder: true }] })).not.toBeNull();
  });

  it('lists step files only, and never timed notes', () => {
    expect(parseReplayIndex({ v: 1, replays: [{ file: 'run.jsonl', title: 'x', placeholder: true }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ file: 'x.steps.json', title: 'x', placeholder: true, notes: [] }] })).toBeNull();
  });

  it('refuses an index with a path in a file name', () => {
    expect(parseReplayIndex({ v: 1, replays: [{ file: '../x.steps.json', title: 'x' }] })).toBeNull();
    expect(parseReplayIndex({ v: 2, replays: [] })).toBeNull();
  });
});
