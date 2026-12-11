/**
 * The picture on /how/ against the code. Every box and every wire names a
 * file in the repository and a pattern that must be found in it, and every
 * priority must equal the constant in the code and the pidin line in the
 * committed log. A box with nothing behind it fails here. A missing file
 * fails: never skip.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { repoBlob } from '../links';
import arch from './arch.json';
import qnx from './qnx.json';

const REPO_ROOT = new URL('../../../../', import.meta.url);
const read = (path: string): string => readFileSync(new URL(path, REPO_ROOT), 'utf8');
/** The one check every proof goes through: the pattern is found in the file. */
const holds = (p: { file: string; pattern: string }): boolean => new RegExp(p.pattern).test(read(p.file));

describe('the picture on /how/', () => {
  it('has the zones, boxes and wires it draws', () => {
    expect(arch.zones.map((z) => z.id)).toEqual(['mac', 'qnx', 'screens']);
    expect(arch.nodes.length).toBeGreaterThanOrEqual(12);
    expect(arch.wires.length).toBeGreaterThanOrEqual(10);
    const ids = new Set(arch.nodes.map((n) => n.id));
    expect(ids.size).toBe(arch.nodes.length);
    for (const n of arch.nodes) expect(arch.zones.some((z) => z.id === n.zone), n.id).toBe(true);
    for (const w of arch.wires) {
      expect(ids.has(w.from), `${w.from}>${w.to}`).toBe(true);
      expect(ids.has(w.to), `${w.from}>${w.to}`).toBe(true);
      expect(['pulse', 'devctl', 'net', 'shm', 'copy']).toContain(w.kind);
    }
  });

  it('every box and wire is found in the code', () => {
    let checked = 0;
    for (const item of [...arch.nodes, ...arch.wires]) {
      const label = 'id' in item ? item.id : `${item.from}>${item.to}`;
      expect(item.proof.length, label).toBeGreaterThan(0);
      for (const p of item.proof) {
        expect(holds(p), `${label}: ${p.pattern} in ${p.file}`).toBe(true);
        checked += 1;
      }
    }
    // A walk that checked nothing would pass in the same words.
    expect(checked).toBeGreaterThanOrEqual(30);
  });

  it('a proof that is not in the code is caught by the same check', () => {
    const real = arch.nodes.find((n) => n.id === 'listener')!.proof[0]!;
    expect(holds(real)).toBe(true);
    expect(holds({ file: real.file, pattern: 'no_such_symbol_in_pull_over' })).toBe(false);
    expect(() => holds({ file: 'src/no/such/file.cpp', pattern: real.pattern })).toThrow();
  });

  it('draws every reader and writer of the shared memory rings', () => {
    const shm = arch.wires.filter((w) => w.to === 'shm').map((w) => w.from).sort();
    // mic writes po_mic and reads po_ref; the listener and the classifier read po_mic; tunes writes po_ref.
    expect(shm).toEqual(['classifier', 'listener', 'mic', 'tunes']);
  });

  it('every priority is the constant in the code', () => {
    const header = read('src/common/priorities.h');
    const slm = read('config/slm/pullover.xml');
    const constant: Record<string, string> = { mic: 'kMic', listener: 'kListener', pullover: 'kPullover', bridge: 'kBridge', classifier: 'kClassifier', tunes: 'kTunes' };
    const withPrio = arch.nodes.filter((n) => n.prio !== undefined);
    expect(withPrio.length).toBe(7);
    for (const n of withPrio) {
      if (n.id === 'pogate') {
        // The gate's priority is set by SLM, in its own component block.
        const block = slm.slice(slm.indexOf('/proc/boot/pogate'));
        expect(/<SLM:priority>(\d+)<\/SLM:priority>/.exec(block)?.[1], n.id).toBe(String(n.prio));
        continue;
      }
      const name = constant[n.id];
      expect(name, n.id).toBeDefined();
      expect(new RegExp(`inline constexpr int ${name!} = (\\d+);`).exec(header)?.[1], n.id).toBe(String(n.prio));
    }
  });

  it('every priority is what pidin read back on the booted guest', () => {
    const log = read(arch.priorityLog);
    for (const n of arch.nodes.filter((x) => x.prio !== undefined)) {
      // The process's first thread: "  94228   1 mic   1001  70f".
      const m = new RegExp(`^\\s*\\d+\\s+1\\s+${n.name}\\s+\\d+\\s+(\\d+)[fr]\\s*$`, 'm').exec(log);
      expect(m?.[1], n.name).toBe(String(n.prio));
    }
    expect(repoBlob(arch.priorityCommit, arch.priorityLog)).not.toBeNull();
    // The link is pinned to the same commit as every log link on the page: the map's commit,
    // which holds the log. (The commit where the code came in does not hold a later log.)
    expect(arch.priorityCommit).toBe(qnx.map.commit);
  });

  it('the warning path is the three highest priorities', () => {
    const ranked = arch.nodes.filter((n) => n.prio !== undefined).sort((a, b) => b.prio - a.prio);
    expect(ranked.slice(0, 3).map((n) => n.id)).toEqual(['mic', 'listener', 'pullover']);
    expect(ranked.slice(0, 3).every((n) => n.warn === true)).toBe(true);
    expect(ranked.slice(3).every((n) => n.warn !== true)).toBe(true);
  });

  it('shows ranks only: no time and no rate', () => {
    const text = JSON.stringify({ nodes: arch.nodes.map((n) => [n.name, n.text, n.role]), wires: arch.wires.map((w) => w.text) });
    expect(text).not.toMatch(/\b\d+(\.\d+)?\s?(ms|us|ns|s|Hz)\b|latency|jitter|faster|on time/i);
  });
});
