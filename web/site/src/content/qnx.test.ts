import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { repoBlob, repoCommit } from '../links';
import content from './qnx.json';

const FULL_SHA = /^[0-9a-f]{40}$/;

describe('the QNX pieces on /how/', () => {
  it('names the map and the commit it was read from', () => {
    expect(content.map.commit).toMatch(FULL_SHA);
    expect(content.map.path).toBe('docs/QNX-MAP.md');
  });

  it('marks a piece WIRED only with a commit and a log that link', () => {
    for (const piece of content.pieces) {
      expect(['WIRED', 'PLANNED', 'CUT'], piece.name).toContain(piece.status);
      expect(piece.sentence, piece.name).not.toBe('');
      if (piece.status !== 'WIRED') {
        expect(piece.evidence, piece.name).toEqual([]);
        continue;
      }
      expect(piece.evidence.length, piece.name).toBeGreaterThan(0);
      for (const e of piece.evidence) {
        expect(repoCommit(e.commit), `${piece.name} ${e.commit}`).not.toBeNull();
        expect(repoBlob(content.map.commit, e.log), `${piece.name} ${e.log}`).not.toBeNull();
        expect(e.log, piece.name).toMatch(/^evidence\//);
      }
    }
  });

  it('shows at least one piece that is not built yet, so the list is not only the good news', () => {
    expect(content.pieces.some((p) => p.status !== 'WIRED')).toBe(true);
  });

  it('points the page at the same map, at the same commit', () => {
    const how = readFileSync(new URL('../../how/index.html', import.meta.url), 'utf8');
    expect(how).toContain(repoBlob(content.map.commit, content.map.path)!);
    expect(how).not.toContain('/blob/main/docs/QNX-MAP.md');
  });
});
