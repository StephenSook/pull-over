/**
 * Text rules for everything a person can read from web/:
 * no em dashes, en dashes or curly quotes, and the two honesty lines are on
 * every public surface.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';

const WEB = join(import.meta.dirname, '..');
const SKIP = new Set(['node_modules', 'dist', '.vite', 'package-lock.json']);
const TEXT = /\.(ts|mjs|js|json|jsonl|html|css|svg|md)$/;

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (SKIP.has(name)) continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (TEXT.test(name)) out.push(path);
  }
  return out;
}

// Built from code points so this file passes its own rule.
const BANNED: [string, string][] = [
  [String.fromCodePoint(0x2014), 'em dash'],
  [String.fromCodePoint(0x2013), 'en dash'],
  [String.fromCodePoint(0x2018), 'curly quote'],
  [String.fromCodePoint(0x2019), 'curly quote'],
  [String.fromCodePoint(0x201c), 'curly quote'],
  [String.fromCodePoint(0x201d), 'curly quote'],
];

const files = walk(WEB);

describe('text rules', () => {
  it('walks the real tree', () => {
    // A scan that walks nothing would pass in the same words.
    expect(files.length).toBeGreaterThanOrEqual(40);
    expect(files.some((f) => f.endsWith(join('site', 'index.html')))).toBe(true);
    expect(files.some((f) => f.endsWith(join('dash', 'index.html')))).toBe(true);
  });

  it('finds a banned character when one is there', () => {
    const sample = `a ${BANNED[0]![0]} b`;
    expect(BANNED.some(([ch]) => sample.includes(ch))).toBe(true);
  });

  it('has no em dashes, en dashes or curly quotes', () => {
    const found: string[] = [];
    for (const file of files) {
      const lines = readFileSync(file, 'utf8').split('\n');
      lines.forEach((line, i) => {
        for (const [ch, name] of BANNED) {
          if (line.includes(ch)) found.push(`${relative(WEB, file)}:${i + 1} ${name}`);
        }
      });
    }
    expect(found).toEqual([]);
  });
});

describe('honesty lines', () => {
  const footer = readFileSync(join(WEB, 'site', 'partials', 'footer.html'), 'utf8');
  const pages = ['index.html', 'judge/index.html', 'evidence/index.html', 'how/index.html', 'app/index.html'];

  it('the site footer carries both lines', () => {
    expect(footer).toContain('Prototype, not for real-world use.');
    expect(footer).toContain('Advisory, not a safety system.');
  });

  it('every site page includes the footer', () => {
    for (const page of pages) {
      expect(readFileSync(join(WEB, 'site', page), 'utf8'), page).toMatch(/<!--\s*include:footer\b/);
    }
  });

  it('the dash carries both lines', () => {
    const dash = readFileSync(join(WEB, 'dash', 'index.html'), 'utf8');
    expect(dash).toMatch(/Prototype/);
    expect(dash).toMatch(/not a safety system/);
  });

  it('the shipped replay is marked as a placeholder in its name and its index entry', () => {
    const index = JSON.parse(readFileSync(join(WEB, 'site', 'public', 'evidence', 'replays', 'index.json'), 'utf8')) as {
      replays: { file: string; placeholder: boolean }[];
    };
    for (const r of index.replays) {
      if (/placeholder/i.test(r.file)) expect(r.placeholder, r.file).toBe(true);
    }
    expect(index.replays.length).toBeGreaterThan(0);
  });

  it('the home page says in its own HTML what the first replay is, before any script runs', () => {
    const index = JSON.parse(readFileSync(join(WEB, 'site', 'public', 'evidence', 'replays', 'index.json'), 'utf8')) as {
      replays: { file: string; placeholder: boolean; origin?: string }[];
    };
    const home = readFileSync(join(WEB, 'site', 'index.html'), 'utf8');
    const first = index.replays[0]!;
    const placeholder = first.placeholder || /placeholder/i.test(first.file);
    expect(home).toContain('<li class="chip">REPLAY</li>');
    if (placeholder) {
      expect(home).toContain('PLACEHOLDER, not a QNX run');
    } else {
      expect(home).not.toContain('PLACEHOLDER, not a QNX run');
      expect(home).toContain(`id="drive-origin">${first.origin}</li>`);
    }
  });

  it('no evidence log is listed without a committed file', () => {
    const manifest = JSON.parse(readFileSync(join(WEB, 'site', 'public', 'evidence', 'manifest.json'), 'utf8')) as {
      logs: { file: string }[];
    };
    for (const log of manifest.logs) {
      expect(statSync(join(WEB, 'site', 'public', 'evidence', log.file)).isFile(), log.file).toBe(true);
    }
  });
});
