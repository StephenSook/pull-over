/**
 * Until submission day the site stays out of search engines, with both a
 * robots.txt and a noindex header. Opening it is one change to each file;
 * this test fails if only one of the two is changed.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const WEB = join(import.meta.dirname, '..');

interface VercelHeader {
  key: string;
  value: string;
}

function noindexHeader(): boolean {
  const cfg = JSON.parse(readFileSync(join(WEB, 'vercel.json'), 'utf8')) as {
    headers?: { source: string; headers: VercelHeader[] }[];
  };
  const all = cfg.headers?.find((h) => h.source === '/(.*)');
  return all?.headers.some((h) => h.key === 'X-Robots-Tag' && h.value.includes('noindex')) ?? false;
}

function robotsClosed(): boolean {
  const robots = readFileSync(join(WEB, 'site', 'public', 'robots.txt'), 'utf8');
  return /^Disallow:\s*\/\s*$/m.test(robots);
}

describe('search engines', () => {
  it('robots.txt and the noindex header agree: both closed or both open', () => {
    expect(robotsClosed()).toBe(noindexHeader());
  });

  it('robots.txt names a user agent', () => {
    expect(readFileSync(join(WEB, 'site', 'public', 'robots.txt'), 'utf8')).toMatch(/^User-agent:\s*\*/m);
  });
});
