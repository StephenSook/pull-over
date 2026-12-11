/**
 * Loading replay files for the site. The list ships as public/replays/index.json; real runs
 * under public/evidence/replays/, placeholders under public/samples/replays/.
 */
import {
  parseReplay,
  parseReplayIndex,
  REPLAY_INDEX,
  replayPath,
  type ReplayEntry,
  type ReplayFrame,
} from '../../shared/replay';

/** Site URL of a replay file. */
export const replayUrl = (entry: ReplayEntry): string => `/${replayPath(entry)}`;

export async function loadReplayIndex(): Promise<ReplayEntry[] | null> {
  try {
    const res = await fetch(`/${REPLAY_INDEX}`, { redirect: 'error', cache: 'no-cache' });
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
    const res = await fetch(replayUrl(entry), { redirect: 'error', cache: 'no-cache' });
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
