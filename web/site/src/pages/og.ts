/**
 * The share picture (Open Graph). It is a page, not a drawing: the dash code
 * draws the poster step of the shipped replay, and scripts/og.mjs captures
 * the page at 1200 by 630 into public/art/og.png.
 */
import { byId } from '../../../shared/dom';
import { indexOfSeq } from '../../../shared/steps';
import { frame } from '../frames';
import { loadReplayIndex, loadSteps } from '../replays';

export async function startOg(): Promise<void> {
  const entry = (await loadReplayIndex())?.[0];
  if (!entry) return;
  const loaded = await loadSteps(entry);
  if (!loaded.ok) return;
  const at = entry.poster === undefined ? -1 : indexOfSeq(loaded.steps, entry.poster);
  const step = loaded.steps[at];
  // No poster step, no picture: the capture script waits for this mark and fails without it.
  if (!step) return;
  frame(byId('og-dash'), step, entry);
  frame(byId('og-phone'), step, entry, false);
  document.documentElement.dataset.ogReady = step.state;
}
