/**
 * The bench numbers on the home page are typed into the copy, so this test
 * recounts them from the counted runs in the repository and fails if the page
 * says anything else. The three results are the current build's own counted
 * set (evidence/prereg-2026-12-11-ml2/software). The limits beside them come
 * from the same set, its fresh alarm clips (../heldout) and the 52 mixes
 * counted on the build before it (prereg-2026-12-11-ml/mixed).
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const REPO_ROOT = new URL('../../../../', import.meta.url);
const SITE = new URL('../../', import.meta.url);

type Row = Record<string, string>;

function rows(path: string): Row[] {
  const [head, ...lines] = readFileSync(new URL(path, REPO_ROOT), 'utf8').trim().split(/\r?\n/);
  const keys = head!.split(',');
  return lines.map((l) => Object.fromEntries(l.split(',').map((v, i) => [keys[i]!, v])));
}

describe("the bench numbers on the home page match the current build's counted runs", () => {
  const runs = rows('evidence/prereg-2026-12-11-ml2/software/runs.csv');
  const of = (cond: string): Row[] => runs.filter((r) => r.cond === cond);
  const normal = of('normal');
  const aiOff = of('AI-off');
  const filterOff = of('REFGATE=0');
  const filterOn = [...normal, ...aiOff];
  const alarms = (set: Row[]): number => set.reduce((a, r) => a + Number(r.c2_false_alarms), 0);
  const home = readFileSync(new URL('index.html', SITE), 'utf8');
  const how = readFileSync(new URL('how/index.html', SITE), 'utf8');

  it('reads the runs it checks against, all valid', () => {
    expect(runs.length).toBe(20);
    expect(runs.every((r) => r.run_valid === '1')).toBe(true);
    for (const set of [normal, aiOff, filterOff]) expect(set.length).toBe(5);
  });

  it('siren under a song: the hits on the current build, with the 52 mixes of the build before it beside them', () => {
    const hits = normal.filter((r) => r.c3_hit === '1').length;
    expect(home).toContain(`On the current build, with another siren clip under a song, the warning came inside the test window in ${hits} of ${normal.length} counted runs.`);
    const mixes = rows('evidence/prereg-2026-12-11-ml/mixed/runs.csv').filter((r) => r.cond === 'normal' && r.hit !== '');
    expect(mixes.length).toBe(52);
    expect(home).toContain(`On ${mixes.length} other siren and song mixes, the build before it warned inside the window in ${mixes.filter((r) => r.hit === '1').length}.`);
  });

  it('song with a siren in it: false alarms with the filter on and off, with the fresh alarm clips beside them', () => {
    const on = alarms(normal);
    const off = alarms(filterOff);
    // The label, the count and its own number of runs together, so the two sides can not swap.
    const side = (label: string, n: number, of: number): string =>
      `<span class="duel__k">${label}</span><span class="duel__n">${n}</span><span class="duel__of">false alarms across ${of} runs</span>`;
    expect(home).toContain(side('Filter on', on, normal.length));
    expect(home).toContain(side('Filter off', off, filterOff.length));
    // Every pass over the fresh alarm clips with the filter on, in either AI setting.
    const passes = new Map<string, number>();
    const clips = new Set<string>();
    const plays = new Map<string, number>();
    for (const r of rows('evidence/prereg-2026-12-11-ml2/heldout/runs.csv')) {
      if (r.cond !== 'normal' && r.cond !== 'AI-off') continue;
      const pass = `${r.cond} ${r.run}`;
      const play = `${pass} ${r.id}`;
      clips.add(r.id!);
      plays.set(play, (plays.get(play) ?? 0) + 1);
      passes.set(pass, (passes.get(pass) ?? 0) + Number(r.false_alarms));
    }
    expect(passes.size).toBe(4);
    const totals = [...passes.values()];
    // Each clip plays twice in every pass: alone, and with the song.
    expect(plays.size).toBe(passes.size * clips.size);
    expect([...plays.values()].every((n) => n === 2)).toBe(true);
    expect(home).toContain(`With the filter on, ${clips.size} clips played twice raised ${Math.min(...totals)} to ${Math.max(...totals)} false alarms per pass.`);
    // Counts are never written as "N in M runs" side by side.
    for (const page of [home, how]) expect(page).not.toMatch(/\d+ in \d+ runs/);
  });

  it('stereo crashed mid-warning: the warning held in every run with the filter on, and was late when a song stayed in the mic', () => {
    const held = (r: Row): boolean => r.r2_up === '1' && r.r2_ref_lost === '1' && r.r2_dropped === '0' && r.r2_final === 'SIREN';
    const n = filterOn.filter(held).length;
    expect(home).toContain(
      `The warning held in ${n} of ${filterOn.length} counted runs with the filter on: ${normal.filter(held).length} with the AI check on, ${aiOff.filter(held).length} with it off.`,
    );
    // Late, not missing: every run raised the warning, outside the window.
    expect(filterOn.every((r) => r.r1_ref_lost === '1' && r.r1_hit === '0' && Number(r.r1_lead) > 8)).toBe(true);
    expect(home).toContain('the stereo crashed before the siren and a song stayed in the mic. There the warning came late in every run.');
  });

  it('names the build on every result, and says the pictures are from an earlier one', () => {
    const cards = home.split('<li class="moment">').slice(1);
    expect(cards.length).toBe(3);
    for (const card of cards) expect(card).toMatch(/current build/i);
    expect(home.match(/<figcaption>[^<]*on an earlier build\.<\/figcaption>/g)?.length).toBe(2);
    // The sets are not the same test, so no page calls one build better than another.
    expect(home).not.toMatch(/improved|better than/i);
  });
});
