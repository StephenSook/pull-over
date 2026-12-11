/**
 * Audio block timing from docs/PREREG.md, Definitions. One source for the
 * evidence page's late-block rule and the replay's "Sound: fresh / late".
 */
export const BLOCK_MS = 64;
export const LATE_AFTER_BLOCKS = 2;
export const LATE_AFTER_MS = BLOCK_MS * LATE_AFTER_BLOCKS;
