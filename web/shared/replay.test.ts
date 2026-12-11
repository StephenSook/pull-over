import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { GOOD } from './fixtures';
import {
  frameIndexAt,
  isPlaceholder,
  parseReplay,
  parseReplayIndex,
  REPLAY_INDEX,
  ReplayPlayer,
  replayPath,
  RUN_DIR,
  segmentsOf,
} from './replay';

const line = (t_ms: number, over: Record<string, unknown> = {}): string =>
  JSON.stringify({ ...GOOD, ...over, t_ms });

const PUBLIC = new URL('../site/public/', import.meta.url);

describe('parseReplay', () => {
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

describe('frames and segments', () => {
  const parsed = parseReplay(
    [
      line(0, { state: 'LISTENING' }),
      line(1000, { state: 'SIREN' }),
      line(1500, { state: 'SIREN', ref: 'LOST' }),
      line(3000, { state: 'LISTENING' }),
      line(4000, { state: 'LISTENING' }),
    ].join('\n'),
  );
  if (!parsed.ok) throw new Error('fixture');
  const { frames } = parsed;

  it('finds the frame in force at a time', () => {
    expect(frameIndexAt(frames, -1)).toBe(-1);
    expect(frameIndexAt(frames, 0)).toBe(0);
    expect(frameIndexAt(frames, 999)).toBe(0);
    expect(frameIndexAt(frames, 1000)).toBe(1);
    expect(frameIndexAt(frames, 2999)).toBe(2);
    expect(frameIndexAt(frames, 99999)).toBe(4);
  });

  it('merges runs of one state for the timeline', () => {
    expect(segmentsOf(frames)).toEqual([
      { state: 'LISTENING', startMs: 0, endMs: 1000 },
      { state: 'SIREN', startMs: 1000, endMs: 3000 },
      { state: 'LISTENING', startMs: 3000, endMs: 4000 },
    ]);
  });

  it('plays against the clock it is given and stops at the end', () => {
    const p = new ReplayPlayer(frames);
    p.play(10_000);
    p.advance(10_400);
    expect(p.positionMs).toBe(400);
    expect(p.frame?.obj.state).toBe('LISTENING');
    p.advance(11_200);
    expect(p.frame?.obj.state).toBe('SIREN');
    expect(p.sinceMs).toBe(GOOD.since_ms + 200);
    p.advance(20_000);
    expect(p.positionMs).toBe(4000);
    expect(p.playing).toBe(false);
    expect(p.ended).toBe(true);
  });

  it('does not move while paused, and seeks inside the recording', () => {
    const p = new ReplayPlayer(frames);
    p.play(0);
    p.advance(100);
    p.pause();
    p.advance(5000);
    expect(p.positionMs).toBe(100);
    p.seek(999_999);
    expect(p.positionMs).toBe(4000);
    p.seek(-5);
    expect(p.positionMs).toBe(0);
  });

  it('loops when asked', () => {
    const p = new ReplayPlayer(frames);
    p.loop = true;
    p.play(0);
    p.advance(4500);
    expect(p.positionMs).toBe(500);
    expect(p.playing).toBe(true);
  });
});

describe('the replay index and the shipped files', () => {
  const index = parseReplayIndex(JSON.parse(readFileSync(new URL(REPLAY_INDEX, PUBLIC), 'utf8')));

  it('parses the shipped index', () => {
    expect(index).not.toBeNull();
    expect(index!.replays.length).toBeGreaterThan(0);
  });

  it('every listed replay file parses under protocol v1', () => {
    for (const entry of index!.replays) {
      const parsed = parseReplay(readFileSync(new URL(replayPath(entry), PUBLIC), 'utf8'));
      expect(parsed, entry.file).toMatchObject({ ok: true });
    }
  });

  it('a file named PLACEHOLDER is a placeholder even if the index forgets to say so', () => {
    expect(isPlaceholder({ file: 'PLACEHOLDER-drive.jsonl', placeholder: false })).toBe(true);
    expect(isPlaceholder({ file: 'run-01.jsonl', placeholder: false })).toBe(false);
    expect(isPlaceholder({ file: 'run-01.jsonl', placeholder: true })).toBe(true);
  });

  it('every hand-made file is marked as a placeholder in its own data too', () => {
    for (const entry of index!.replays.filter(isPlaceholder)) {
      const parsed = parseReplay(readFileSync(new URL(replayPath(entry), PUBLIC), 'utf8'));
      if (!parsed.ok) throw new Error(entry.file);
      for (const f of parsed.frames) expect(f.obj.qnx).toContain('PLACEHOLDER');
    }
  });

  it('places placeholders under samples/ and real runs under evidence/', () => {
    expect(replayPath({ file: 'PLACEHOLDER-drive.jsonl', placeholder: true })).toBe('samples/replays/PLACEHOLDER-drive.jsonl');
    expect(replayPath({ file: 'run-01.jsonl', placeholder: true })).toBe('samples/replays/run-01.jsonl');
    expect(replayPath({ file: 'run-01.jsonl', placeholder: false })).toBe('evidence/replays/run-01.jsonl');
  });

  it('keeps every hand-made file out of the public evidence folder', () => {
    const dir = new URL(RUN_DIR, PUBLIC);
    const files = existsSync(dir) ? readdirSync(dir) : [];
    expect(files.filter((f) => /placeholder/i.test(f))).toEqual([]);
    for (const entry of index!.replays) {
      if (!isPlaceholder(entry)) continue;
      expect(existsSync(new URL(RUN_DIR + entry.file, PUBLIC)), entry.file).toBe(false);
    }
  });

  it('refuses an index with a path in a file name', () => {
    expect(parseReplayIndex({ v: 1, replays: [{ file: '../x.jsonl', title: 'x' }] })).toBeNull();
    expect(parseReplayIndex({ v: 2, replays: [] })).toBeNull();
  });
});
