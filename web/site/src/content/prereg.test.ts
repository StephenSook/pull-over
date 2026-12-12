/**
 * The bench numbers on the site are typed into the copy, so this test
 * recounts them from the PREREG results in the repository and fails if the
 * pages say anything else. Source: evidence/prereg/summary.txt and runs.csv.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const REPO_ROOT = new URL('../../../../', import.meta.url);
const SITE = new URL('../../', import.meta.url);

function summary(): Map<string, Record<string, number>> {
  const out = new Map<string, Record<string, number>>();
  for (const line of readFileSync(new URL('evidence/prereg/summary.txt', REPO_ROOT), 'utf8').split('\n')) {
    const m = /^([\w=-]+): (.*)$/.exec(line.trim());
    if (!m || line.startsWith('#')) continue;
    const fields: Record<string, number> = {};
    for (const kv of m[2]!.split(/\s+/)) {
      const [k, v] = kv.split('=');
      if (k && v !== undefined) fields[k] = Number(v);
    }
    out.set(m[1]!, fields);
  }
  return out;
}

function runs(): Record<string, string>[] {
  const [head, ...rows] = readFileSync(new URL('evidence/prereg/runs.csv', REPO_ROOT), 'utf8').trim().split('\n');
  const keys = head!.split(',');
  return rows.map((r) => Object.fromEntries(r.split(',').map((v, i) => [keys[i]!, v])));
}

describe('the bench numbers on the site match the PREREG results', () => {
  const s = summary();
  const normal = s.get('normal')!;
  const gateOff = s.get('REFGATE=0')!;
  const kill = s.get('stereo-kill')!;
  const gateOn = [...s.entries()].filter(([k]) => k !== 'REFGATE=0').map(([, v]) => v);
  const fa = gateOn.reduce((a, v) => a + v.c2_false_alarms!, 0);
  const faRuns = gateOn.reduce((a, v) => a + v.runs!, 0);
  const misses = runs().filter((r) => r.cond === 'normal' && r.c3_hit === '0');
  const home = readFileSync(new URL('index.html', SITE), 'utf8');
  const how = readFileSync(new URL('how/index.html', SITE), 'utf8');

  it('reads the results it checks against', () => {
    expect(s.size).toBe(5);
    expect(normal.runs).toBe(5);
  });

  it('siren under a song: the normal hits, and that the misses warned late', () => {
    // A miss with a lead was a late warning, not a missing one.
    expect(misses.every((r) => Number(r.c3_lead) > 0)).toBe(true);
    const line = `the warning came inside the test window in ${normal.c3_hits} of ${normal.runs}. In the other ${misses.length} it came late.`;
    expect(home).toContain(line);
    // /how/ keeps two lines per step and leaves the counts to home and /evidence/.
    // If it shows this count again, it must be this one.
    if (how.includes('inside the test window in')) expect(how).toContain(`inside the test window in ${normal.c3_hits} of ${normal.runs} runs`);
  });

  it('song with a siren in it: false alarms with the filter on and off, each count next to its own number of runs', () => {
    const s1 = fa === 1 ? '' : 's';
    const s2 = gateOff.c2_false_alarms === 1 ? '' : 's';
    expect(home).toContain(`<span class="duel__n">${fa}</span><span class="duel__of">false alarm${s1} across ${faRuns} runs</span>`);
    expect(home).toContain(`<span class="duel__n">${gateOff.c2_false_alarms}</span><span class="duel__of">false alarm${s2} across ${gateOff.runs} runs</span>`);
    if (/false alarms? across/.test(how)) {
      expect(how).toContain(`${fa} false alarm${s1} across ${faRuns} runs with the filter on, and ${gateOff.c2_false_alarms} false alarm${s2} across ${gateOff.runs} runs with it off`);
    }
    // Unequal run counts are never written as "N in M runs" side by side.
    for (const page of [home, how]) expect(page).not.toMatch(/\d+ in \d+ runs/);
  });

  it('stereo killed: the siren still raised the warning', () => {
    expect(home).toContain(`still raised the warning in ${kill.c3_hits} of ${kill.runs} counted runs.`);
  });
});
