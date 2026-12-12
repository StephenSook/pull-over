/**
 * The status words on /how/. The legend explains only the words the pieces on
 * the page show, so a word no piece uses (PLANNED, today) is not on the page.
 */
export type PieceStatus = 'WIRED' | 'PLANNED' | 'CUT';

const ORDER: readonly PieceStatus[] = ['WIRED', 'PLANNED', 'CUT'];

export const STATUS_MEANING: Record<PieceStatus, string> = {
  WIRED: 'Built, with a committed log that shows it ran.',
  PLANNED: 'Not built yet.',
  CUT: 'Dropped. The row says why.',
};

/**
 * The word a piece shows. WIRED only when every piece of its evidence links;
 * anything else that is not CUT shows as PLANNED.
 */
export function pieceStatus(status: string, evidenceLinks: boolean): PieceStatus {
  if (status === 'WIRED' && evidenceLinks) return 'WIRED';
  return status === 'CUT' ? 'CUT' : 'PLANNED';
}

/** The legend entries for the words shown, each once, in a fixed order. */
export function legendFor(shown: Iterable<PieceStatus>): PieceStatus[] {
  const used = new Set(shown);
  return ORDER.filter((s) => used.has(s));
}
