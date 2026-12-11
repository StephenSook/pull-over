import { describe, expect, it } from 'vitest';
import type { Step } from '../../shared/steps';
import { chapterInForce, placeChapters, stepForSlot } from './chapters';

const step = (seq: number, state: Step['state']): Step => ({
  seq, boot_id: 'b', state, pattern: 'none', trend: 'unknown', ref: 'OK', ai: 'ON', side: 'right',
  source: 'REPLAY', procs: {}, qnx: 'QNX', sound: 'fresh',
});
const steps = [step(10, 'LISTENING'), step(11, 'SIREN'), step(12, 'CLEARING'), step(13, 'NO_SOUND'), step(14, 'SIREN')];

describe('chapters keep their place', () => {
  it('places each chapter on the step that starts at its seq', () => {
    const placed = placeChapters({ chapters: [{ label: 'A', seq: 11 }, { label: 'B', seq: 13 }, { label: 'C', seq: 14 }] }, steps);
    expect(placed).toEqual([{ label: 'A', index: 1 }, { label: 'B', index: 3 }, { label: 'C', index: 4 }]);
    expect(stepForSlot(placed, 2, steps)?.seq).toBe(14);
  });

  it('a chapter that is not in the file leaves its slot empty, and the later ones do not move up', () => {
    const placed = placeChapters({ chapters: [{ label: 'A', seq: 11 }, { label: 'gone', seq: 999 }, { label: 'C', seq: 14 }] }, steps);
    expect(placed.map((c) => c.index)).toEqual([1, -1, 4]);
    // The frame marked with the second place shows nothing, never the third chapter's step.
    expect(stepForSlot(placed, 1, steps)).toBeNull();
    // The frame marked with the third place still shows the third chapter.
    expect(stepForSlot(placed, 2, steps)?.seq).toBe(14);
    expect(stepForSlot(placed, 0, steps)?.seq).toBe(11);
  });

  it('a missing first chapter does not put the second chapter under the first heading', () => {
    const placed = placeChapters({ chapters: [{ label: 'gone', seq: 999 }, { label: 'B', seq: 13 }] }, steps);
    expect(stepForSlot(placed, 0, steps)).toBeNull();
    expect(stepForSlot(placed, 1, steps)?.seq).toBe(13);
    expect(stepForSlot(placed, 7, steps)).toBeNull();
  });

  it('names the chapter in force at a step, skipping one that is not in the file', () => {
    const placed = placeChapters({ chapters: [{ label: 'A', seq: 11 }, { label: 'gone', seq: 999 }, { label: 'C', seq: 14 }] }, steps);
    expect(chapterInForce(placed, 0)).toBe(-1);
    expect(chapterInForce(placed, 1)).toBe(0);
    expect(chapterInForce(placed, 3)).toBe(0);
    expect(chapterInForce(placed, 4)).toBe(2);
    expect(placeChapters({}, steps)).toEqual([]);
  });
});
