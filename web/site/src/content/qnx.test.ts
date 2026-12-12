import { readFileSync, statSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { STATUS_MEANING, type PieceStatus } from '../legend';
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

  it('has one piece per row of the map in the repository, with the same count for each status', () => {
    // A missing map fails: never skip. When the map changes, this fails until
    // the matching entry in qnx.json is edited (and map.commit moved).
    const map = readFileSync(new URL('../../../../docs/QNX-MAP.md', import.meta.url), 'utf8');
    const rows = map.split('\n').filter((l) => l.startsWith('| ') && !l.startsWith('| QNX feature') && !l.startsWith('|---'));
    const inMap = (status: string): number => rows.filter((r) => r.split('|')[4]?.trim() === status).length;
    const onSite = (status: string): number => content.pieces.filter((p) => p.status === status).length;
    expect(rows.length).toBeGreaterThanOrEqual(21);
    expect(content.pieces.length).toBe(rows.length);
    for (const status of ['WIRED', 'PLANNED', 'CUT']) expect(onSite(status), status).toBe(inMap(status));
    expect(onSite('WIRED')).toBeGreaterThanOrEqual(17);
  });

  it('gives every piece its own id, so one edit changes one row', () => {
    const ids = content.pieces.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z0-9-]+$/);
  });

  it('every log a WIRED piece names is in the repository and is not empty', () => {
    for (const piece of content.pieces) {
      for (const e of piece.evidence) {
        expect(statSync(new URL(`../../../../${e.log}`, import.meta.url)).size, `${piece.name} ${e.log}`).toBeGreaterThan(0);
      }
    }
  });

  it('explains every status word a piece uses in the legend on the page', () => {
    // The legend is drawn from the pieces (site/src/legend.ts): one entry per word shown.
    for (const status of new Set(content.pieces.map((p) => p.status))) {
      expect(['WIRED', 'PLANNED', 'CUT'], status).toContain(status);
      expect(STATUS_MEANING[status as PieceStatus], status).not.toBe('');
    }
  });

  it('points the page at the same map, at the same commit', () => {
    const how = readFileSync(new URL('../../how/index.html', import.meta.url), 'utf8');
    expect(how).toContain(repoBlob(content.map.commit, content.map.path)!);
    expect(how).not.toContain('/blob/main/docs/QNX-MAP.md');
  });
});
