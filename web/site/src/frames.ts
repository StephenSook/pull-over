/**
 * Still frames of the shipped replay: the real dash renderer drawing one
 * step. Used by the home page and by the share picture, so neither can show
 * a screen the dash would not draw.
 */
import { mountDash } from '../../shared/render';
import { isPlaceholder, type ReplayEntry } from '../../shared/replay';
import { stepObject, type Step } from '../../shared/steps';
import { viewOf, type DashView } from '../../shared/view';

/** One step as the dash draws it. `origin` off leaves only the REPLAY label, for a small screen whose caption says the rest. */
export function stepView(s: Step, entry: ReplayEntry, origin = true): DashView {
  return viewOf(
    { kind: 'state', obj: stepObject(s), sinceMs: 0, lastKnown: null },
    {
      placeholder: isPlaceholder(entry),
      recordedSource: s.source,
      ...(origin && entry.origin ? { origin: entry.origin } : {}),
      replay: true,
      sound: s.sound,
    },
  );
}

/** A still frame: the real renderer, one step, no player. */
export function frame(root: HTMLElement, s: Step, entry: ReplayEntry, origin = true): void {
  mountDash(root, { announce: false }).update(stepView(s, entry, origin));
}
