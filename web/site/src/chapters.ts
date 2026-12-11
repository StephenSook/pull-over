/**
 * Where the chapters of a replay sit in its steps. Every chapter keeps its
 * place in the list, so "chapter 2" is the same one for the buttons and for
 * the frames beside the bench results. A chapter that names no step of the
 * file has index -1: it gets no button and no frame, and it never makes a
 * later chapter move up into its slot.
 */
import type { ReplayEntry } from '../../shared/replay';
import { indexOfSeq, type Step } from '../../shared/steps';

export interface PlacedChapter {
  label: string;
  /** The step this chapter jumps to, or -1 when the file has no such step. */
  index: number;
}

export function placeChapters(entry: Pick<ReplayEntry, 'chapters'>, steps: readonly Step[]): PlacedChapter[] {
  return (entry.chapters ?? []).map((c) => ({ label: c.label, index: indexOfSeq(steps, c.seq) }));
}

/** The step to draw in the frame marked with this chapter's place, or null: never another chapter's step. */
export function stepForSlot(chapters: readonly PlacedChapter[], slot: number, steps: readonly Step[]): Step | null {
  const c = chapters[slot];
  return c && c.index >= 0 ? (steps[c.index] ?? null) : null;
}

/** The place of the chapter in force at a step: the last placed chapter at or before it, or -1. */
export function chapterInForce(chapters: readonly PlacedChapter[], stepIndex: number): number {
  let current = -1;
  chapters.forEach((c, i) => {
    if (c.index >= 0 && c.index <= stepIndex) current = i;
  });
  return current;
}
