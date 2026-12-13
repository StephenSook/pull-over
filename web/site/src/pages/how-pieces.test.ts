// @vitest-environment happy-dom
import { expect, it } from 'vitest';
import content from '../content/qnx.json';
import { startHow } from './how';

it('every WIRED piece keeps its commit and log links, in a closed Log under its sentence', () => {
  document.body.innerHTML = '<div id="arch"></div><div id="prio"></div><ul id="qnx-legend"></ul><ul id="qnx-list"></ul>';
  startHow();
  expect(content.pieces.length).toBeGreaterThan(0);
  for (const piece of content.pieces) {
    const card = document.getElementById(`qnx-${piece.id}`)!;
    const fold = card.querySelector('details');
    expect(fold === null, piece.name).toBe(piece.status !== 'WIRED');
    expect(card.textContent).toContain(piece.sentence);
    if (!fold) continue;
    expect(fold.open, piece.name).toBe(false);
    expect(fold.querySelector('summary')?.textContent).toBe('Log');
    expect(fold.querySelectorAll('a').length, piece.name).toBe(piece.evidence.length * 2);
    expect(card.querySelectorAll('a').length, piece.name).toBe(piece.evidence.length * 2);
  }
});
