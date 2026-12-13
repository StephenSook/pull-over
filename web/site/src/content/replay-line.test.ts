/**
 * The line beside Play and beside each link to the dash by itself says when
 * the red warning comes. That is the replay's pace on a web page, not a QNX
 * time. This test plays the shipped steps against the same clock ticks the
 * two pages use, and fails if the line says another number.
 */
import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { parseSteps, StepPlayer } from '../../../shared/steps';

const SITE = new URL('../../', import.meta.url);
const read = (path: string): string => readFileSync(new URL(path, SITE), 'utf8');

/** Milliseconds from Play to the first SIREN step, with one tick every tickMs. */
function firstSiren(tickMs: number): number {
  const index = JSON.parse(read('public/evidence/replays/index.json')) as { replays: { file: string }[] };
  const parsed = parseSteps(JSON.parse(read(`public/evidence/replays/${index.replays[0]!.file}`)));
  if (!parsed.ok) throw new Error(parsed.error);
  const player = new StepPlayer(parsed.steps);
  expect(player.step.state).toBe('NO_SOUND');
  player.play(0);
  let now = 0;
  while (player.step.state !== 'SIREN' && now < 60_000) {
    now += tickMs;
    player.advance(now);
  }
  expect(player.step.state).toBe('SIREN');
  return now;
}

it('says the true second, by the Play button and by both links to the dash', () => {
  const dashTick = Number(/const REFRESH_MS = (\d+);/.exec(read('../dash/src/main.ts'))?.[1]);
  expect(dashTick).toBeGreaterThan(0);
  const home = Math.round(firstSiren(1000 / 60) / 1000);
  expect(Math.round(firstSiren(dashTick) / 1000)).toBe(home);
  const line = `Starts in silence. The red warning comes after about ${home} seconds.`;
  expect(read('index.html').split(line).length - 1).toBe(2);
  expect(read('judge/index.html')).toContain(line);
});
