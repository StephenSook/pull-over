import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import content from './content/qnx.json';
import { legendFor, pieceStatus, STATUS_MEANING } from './legend';

describe('the status legend on /how/', () => {
  it('lists only the status words the pieces on the page use, in a fixed order', () => {
    expect(legendFor(['WIRED', 'WIRED'])).toEqual(['WIRED']);
    expect(legendFor(['CUT', 'WIRED', 'CUT'])).toEqual(['WIRED', 'CUT']);
    expect(legendFor(['PLANNED', 'CUT', 'WIRED'])).toEqual(['WIRED', 'PLANNED', 'CUT']);
    expect(legendFor([])).toEqual([]);
  });

  it('shows a piece as WIRED only when its evidence links, and as PLANNED otherwise unless it was CUT', () => {
    expect(pieceStatus('WIRED', true)).toBe('WIRED');
    expect(pieceStatus('WIRED', false)).toBe('PLANNED');
    expect(pieceStatus('CUT', false)).toBe('CUT');
    expect(pieceStatus('PLANNED', true)).toBe('PLANNED');
  });

  it('explains every status word a piece in qnx.json can show', () => {
    for (const piece of content.pieces) {
      for (const linked of [true, false]) {
        expect(STATUS_MEANING[pieceStatus(piece.status, linked)], piece.name).not.toBe('');
      }
    }
  });

  it('has no unused word on the page today: every piece is WIRED, so the legend is WIRED alone', () => {
    const shown = content.pieces.map((p) => pieceStatus(p.status, p.evidence.length > 0));
    expect(legendFor(shown)).toEqual(['WIRED']);
  });

  it('keeps no status word in the page HTML itself: the legend is drawn from the pieces', () => {
    const how = readFileSync(new URL('../how/index.html', import.meta.url), 'utf8');
    expect(how).toContain('id="qnx-legend"');
    expect(how).not.toContain('PLANNED');
    expect(how).not.toContain('Not built yet');
    expect(how).not.toMatch(/status--(wired|planned|cut)/);
  });
});
