/** Counts only. tools/site_recounts.py checks these rows against the raw logs in host CI. */
import manifest from './later-totals.json';

type Key = keyof typeof manifest.totals;
type Totals = Record<Key, number[]>;
export type Section = { title: string; rows: [string, string][] };
export const laterHash = manifest.sha256;

export function recountLater(raw: unknown): Totals {
  const keys = Object.keys(manifest.totals) as Key[];
  if (!keys.length || !raw || typeof raw !== 'object' || Object.keys(raw).length !== keys.length) {
    throw new Error('Missing group');
  }
  const result = {} as Totals;
  for (const key of keys) {
    const rows = (raw as Record<string, unknown>)[key];
    const [count, ...expected] = manifest.totals[key];
    if (!Array.isArray(rows) || !rows.length || rows.length !== count || !expected.length) throw new Error(key);
    const seen = new Set<string>();
    const sums = expected.map((): number => 0);
    for (const row of rows as unknown[]) {
      if (!Array.isArray(row) || row.length !== sums.length + 1) throw new Error(key);
      const [id, ...cells] = row as unknown[];
      if (typeof id !== 'string' || !id || seen.has(id)) throw new Error(key);
      seen.add(id);
      cells.forEach((value, i) => {
        if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) throw new Error(key);
        sums[i] = sums[i]! + value;
      });
    }
    if (sums.some((v, i) => v !== expected[i])) throw new Error(key);
    result[key] = [seen.size, ...sums];
  }
  return result;
}

export function sections(t: Totals): Section[] {
  const builds = [1, 2, 3] as const;
  const settings = ['AI and gate on', 'AI off', 'Gate off', 'Both off'];
  const passes = [t.alarms0, t.alarms1, t.alarms2, t.alarms3, t.alarms4];
  const valid = passes.reduce((n, p) => n + p[1]!, 0);
  const runs = passes.reduce((n, p) => n + p[0]!, 0);
  const software: Section = { title: 'Software replay', rows: [] };
  const live: Section = { title: 'Live through the Rust gate', rows: [] };
  const sound: Section = { title: 'Live through io-snd', rows: [] };
  for (const b of builds) {
    const on = t[`software${b}_0`];
    const off = t[`software${b}_1`];
    const noGate = t[`software${b}_2`];
    const neither = t[`software${b}_3`];
    const n = on[5]! + off[5]!;
    software.rows.push(
      [`Build ${b}, gate on`, `${on[4]! + off[4]!} of ${n} mixed hits. ${on[8]! + off[8]!} warnings held after the cut.`],
      ['Song still in the mic', `${on[6]! + off[6]!} of ${on[7]! + off[7]!} hits after the cut`],
      ['Car alarm B', `${on[10]!} false alarms with AI on, ${off[10]!} with AI off`],
      [`Build ${b}, gate off`, `${noGate[4]! + neither[4]!} of ${noGate[5]! + neither[5]!} mixed hits. ${noGate[3]! + neither[3]!} song-only false alarms.`],
    );
    for (const cabin of ['music', 'room'] as const) {
      const [count, hits, alarms] = t[`${cabin}${b}`];
      live.rows.push([`Build ${b}, ${cabin}`, `${hits!} of ${count!} hits, ${alarms!} false alarms`]);
    }
    const [count, hits, sirens, before, quiet, music, recovery] = t[`sound${b}`];
    sound.rows.push(
      [`Set ${b}`, `${hits!} of ${sirens!} hits, ${recovery!} of ${count!} recoveries`],
      ['False alarms', `${before!} before playback, ${quiet!} in quiet runs, ${music!} with music`],
    );
  }
  return [
    { title: 'Fresh alarms, build 3', rows: [
      ['Valid clip runs', `${valid} of ${runs}`],
      ['Gate on, AI on', passes.slice(0, 3).map((p) => p[2]).join(' / ') + ' false alarms'],
      ['Gate on, AI off', `${t.alarms3[2]!} false alarms`],
      ['Gate off', `${t.alarms4[2]!} false alarms`],
      ['Gate off, no song', `${t.otherAlarms[1]!} of ${t.otherAlarms[0]!} non-car alarms triggered SIREN`],
    ] },
    { title: 'MIXED, build 2', rows: [t.mixed0, t.mixed1, t.mixed2, t.mixed3].map((p, i) =>
      [settings[i]!, `${p[1]!} of ${p[2]!} hits, ${p[3]!} song-only false alarms`]) },
    live, software, sound,
    { title: 'Mac microphone, mic16k', rows: [t.mac0, t.mac1, t.mac2, t.mac3].map((p, i) =>
      [['Room', 'Room + siren', 'Music', 'Music + siren'][i]!, `${p[2]!} false alarms${i % 2 ? (p[1] ? ', hit' : ', miss') : ''}`]) },
  ];
}
