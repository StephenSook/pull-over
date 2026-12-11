/** Loading replay files for the site. The list and the files ship under public/evidence/replays/. */
import { parseReplay, parseReplayIndex, type ReplayEntry, type ReplayFrame } from '../../shared/replay';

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

export type LoadedReplay =
  | { ok: true; text: string; frames: ReplayFrame[]; durationMs: number }
  | { ok: false; reason: string };

export async function loadReplay(entry: ReplayEntry): Promise<LoadedReplay> {
  let text: string;
  try {
    const res = await fetch(`${REPLAY_DIR}${entry.file}`, { redirect: 'error', cache: 'no-cache' });
    if (!res.ok) return { ok: false, reason: `Could not load ${entry.file}.` };
    text = await res.text();
  } catch {
    return { ok: false, reason: `Could not load ${entry.file}.` };
  }
  const parsed = parseReplay(text);
  if (!parsed.ok) {
    const first = parsed.errors[0];
    return { ok: false, reason: first ? `${entry.file}, line ${first.line}: ${first.error}.` : `${entry.file} could not be read.` };
  }
  if (parsed.frames.length === 0) return { ok: false, reason: `${entry.file} is empty.` };
  return { ok: true, text, frames: parsed.frames, durationMs: parsed.durationMs };
}
