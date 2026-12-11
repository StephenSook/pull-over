import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { GOOD } from './fixtures';
import {
  frameIndexAt,
  isPlaceholder,
  parseReplay,
  parseReplayIndex,
  ReplayPlayer,
  segmentsOf,
} from './replay';

const line = (t_ms: number, over: Record<string, unknown> = {}): string =>
  JSON.stringify({ ...GOOD, ...over, t_ms });

const REPLAY_DIR = new URL('../site/public/evidence/replays/', import.meta.url);
const REPO_ROOT = new URL('../../', import.meta.url);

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
  const index = parseReplayIndex(JSON.parse(readFileSync(new URL('index.json', REPLAY_DIR), 'utf8')));

  it('parses the shipped index', () => {
    expect(index).not.toBeNull();
    expect(index!.replays.length).toBeGreaterThan(0);
  });

  it('every listed replay file parses under protocol v1', () => {
    for (const entry of index!.replays) {
      const parsed = parseReplay(readFileSync(new URL(entry.file, REPLAY_DIR), 'utf8'));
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
      const parsed = parseReplay(readFileSync(new URL(entry.file, REPLAY_DIR), 'utf8'));
      if (!parsed.ok) throw new Error(entry.file);
      for (const f of parsed.frames) expect(f.obj.qnx).toContain('PLACEHOLDER');
    }
  });

  it('the home page and the dash play a real QNX run first', () => {
    const first = index!.replays[0]!;
    expect(isPlaceholder(first)).toBe(false);
    expect(first.origin).toMatch(/QNX/);
    expect(first.origin).toMatch(/not a live mic/);
    expect(first.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(first.recorded?.commit).toMatch(/^[0-9a-f]{40}$/);
  });

  it('every real replay is the recorded bytes: the hash in the index, and real QNX objects', () => {
    for (const entry of index!.replays.filter((e) => !isPlaceholder(e))) {
      const bytes = readFileSync(new URL(entry.file, REPLAY_DIR));
      expect(entry.sha256, entry.file).toBeDefined();
      expect(createHash('sha256').update(bytes).digest('hex'), entry.file).toBe(entry.sha256);
      const parsed = parseReplay(bytes.toString('utf8'));
      if (!parsed.ok) throw new Error(entry.file);
      const boots = new Set(parsed.frames.map((f) => f.obj.boot_id));
      expect(boots.size, entry.file).toBe(1);
      for (const f of parsed.frames) {
        expect(f.obj.qnx, entry.file).toMatch(/^QNX /);
        expect(f.obj.qnx, entry.file).not.toMatch(/MOCK|PLACEHOLDER/i);
      }
      // seq never goes backwards inside one boot.
      const seqs = parsed.frames.map((f) => f.obj.seq);
      expect([...seqs].sort((a, b) => a - b), entry.file).toEqual(seqs);
    }
  });

  it('a real replay matches its source file byte for byte when the source is in this tree', () => {
    // Until the QNX lane is merged the source is not in this tree: then the hash test above holds the bytes.
    for (const entry of index!.replays.filter((e) => !isPlaceholder(e) && e.recorded)) {
      const source = new URL(entry.recorded!.path, REPO_ROOT);
      if (!existsSync(source)) continue;
      expect(readFileSync(new URL(entry.file, REPLAY_DIR)).equals(readFileSync(source)), entry.file).toBe(true);
    }
  });

  it('captions on a real replay never call the recorded sound live, and never say LOST before the stream does', () => {
    for (const entry of index!.replays.filter((e) => !isPlaceholder(e))) {
      const parsed = parseReplay(readFileSync(new URL(entry.file, REPLAY_DIR), 'utf8'));
      if (!parsed.ok) throw new Error(entry.file);
      const firstLost = parsed.frames.find((f) => f.obj.ref === 'LOST')?.t_ms ?? Infinity;
      expect(entry.notes?.length, entry.file).toBeGreaterThan(0);
      for (const n of entry.notes ?? []) {
        expect(n.t_ms, n.text).toBeLessThanOrEqual(parsed.durationMs);
        expect(n.text, n.text).not.toMatch(/\blive\b/i);
        if (n.t_ms < firstLost) expect(n.text, n.text).not.toMatch(/\blost\b/i);
        // The cabin is a software mix, the siren a recorded clip: never a microphone hearing a room.
        expect(n.text, n.text).not.toMatch(/microphone hears|hears it|real siren|real ambulance/i);
        expect(n.text, n.text).not.toMatch(/our own (music|songs?)/i);
      }
    }
  });

  it('says what is known to be wrong in a real recording, next to the file', () => {
    for (const entry of index!.replays.filter((e) => !isPlaceholder(e))) {
      const parsed = parseReplay(readFileSync(new URL(entry.file, REPLAY_DIR), 'utf8'));
      if (!parsed.ok) throw new Error(entry.file);
      // A frame recorded as LIVE with nothing connected must be explained, not shown as live.
      if (parsed.frames.some((f) => f.recordedSource === 'LIVE')) {
        expect(entry.caveats?.some((c) => c.includes('LIVE')), entry.file).toBe(true);
      }
      // The caption on screen during a frame recorded as LIVE says there was no input.
      for (const f of parsed.frames.filter((x) => x.recordedSource === 'LIVE')) {
        const caption = (entry.notes ?? []).filter((n) => n.t_ms <= f.t_ms).at(-1)?.text ?? '';
        expect(caption, `t_ms ${f.t_ms}`).toMatch(/no input/i);
      }
    }
  });

  it('keeps where a run was recorded, and refuses a real run that does not say', () => {
    const real = {
      file: 'run-01.jsonl',
      title: 'Run 1',
      placeholder: false,
      origin: 'QNX 8.0 in QEMU. Recorded sound, not a live mic',
      sha256: 'a'.repeat(64),
      recorded: { commit: 'b'.repeat(40), path: 'evidence/target/run.jsonl', log: 'evidence/target/run.log' },
    };
    expect(parseReplayIndex({ v: 1, replays: [real] })?.replays[0]).toMatchObject(real);
    expect(parseReplayIndex({ v: 1, replays: [{ ...real, caveats: ['A known defect.'] }] })?.replays[0]?.caveats).toEqual([
      'A known defect.',
    ]);
    expect(parseReplayIndex({ v: 1, replays: [{ ...real, caveats: [3] }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...real, origin: '' }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...real, origin: undefined }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...real, sha256: 'xyz' }] })).toBeNull();
    expect(parseReplayIndex({ v: 1, replays: [{ ...real, recorded: { ...real.recorded, commit: 'main' } }] })).toBeNull();
    // A placeholder needs no origin: it is labelled as a placeholder instead.
    expect(parseReplayIndex({ v: 1, replays: [{ file: 'PLACEHOLDER-x.jsonl', title: 'x', placeholder: true }] })).not.toBeNull();
  });

  it('refuses an index with a path in a file name', () => {
    expect(parseReplayIndex({ v: 1, replays: [{ file: '../x.jsonl', title: 'x' }] })).toBeNull();
    expect(parseReplayIndex({ v: 2, replays: [] })).toBeNull();
  });
});
