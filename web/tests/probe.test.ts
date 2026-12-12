/**
 * The judging probe (tools/judging_probe.py) expects one string per route. Each
 * must be on its own page and on no other, or a wrong page could pass for it.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const ROOT = join(import.meta.dirname, '..', '..');
const table = JSON.parse(readFileSync(join(ROOT, 'tools', 'judging_probe.json'), 'utf8')) as {
  routes: { name: string; path: string; source: string; expect: string }[];
  image: { path: string; source: string; min_bytes: number };
};
const html = (p: string): string => readFileSync(join(ROOT, p), 'utf8');
const count = (hay: string, needle: string): number => hay.split(needle).length - 1;

describe('the judging probe route table', () => {
  it('checks every page judges open', () => {
    expect(table.routes.map((r) => r.path).sort()).toEqual(['/', '/app/', '/dash/', '/evidence/', '/how/', '/judge/']);
  });

  it("gives each route a string found once on its own page and on no other page", () => {
    for (const r of table.routes) {
      expect(count(html(r.source), r.expect), `${r.name} on its own page`).toBe(1);
      for (const other of table.routes) {
        if (other !== r) expect(html(other.source), `${r.name} string on ${other.name}`).not.toContain(r.expect);
      }
    }
  });

  it('expects a real PNG at the image path, larger than its floor', () => {
    const png = readFileSync(join(ROOT, table.image.source));
    expect([...png.subarray(0, 8)]).toEqual([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    expect(png.length).toBeGreaterThan(table.image.min_bytes);
    expect(table.image.path).toBe('/art/og.png');
  });
});
