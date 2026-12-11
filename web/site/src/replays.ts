/** Loading replay steps for the site. The list and the step files ship under public/evidence/replays/. */
import { parseReplayIndex, type ReplayEntry } from '../../shared/replay';
import { parseSteps, type Step } from '../../shared/steps';

export const REPLAY_DIR = '/evidence/replays/';

export async function loadReplayIndex(): Promise<ReplayEntry[] | null> {
  try {
    const res = await fetch(`${REPLAY_DIR}index.json`, { redirect: 'error', cache: 'no-cache' });
    if (!res.ok) return null;
    return parseReplayIndex(await res.json())?.replays ?? null;
  } catch {
    return null;
  }
}

export type LoadedSteps = { ok: true; text: string; steps: Step[] } | { ok: false; reason: string };

/** Loads a step file. A file with any bad step is refused whole, and the reason names the step. */
export async function loadSteps(entry: ReplayEntry): Promise<LoadedSteps> {
  let text: string;
  try {
    const res = await fetch(`${REPLAY_DIR}${entry.file}`, { redirect: 'error', cache: 'no-cache' });
    if (!res.ok) return { ok: false, reason: `Could not load ${entry.file}.` };
    text = await res.text();
  } catch {
    return { ok: false, reason: `Could not load ${entry.file}.` };
  }
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { ok: false, reason: `${entry.file} is not valid JSON.` };
  }
  const parsed = parseSteps(raw);
  if (!parsed.ok) return { ok: false, reason: `${entry.file}: ${parsed.error}.` };
  return { ok: true, text, steps: parsed.steps };
}
