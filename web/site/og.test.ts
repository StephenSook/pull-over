import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { OG_IMAGE, ogTags, pageUrl, SITE_ORIGIN, withOg } from './og';

const SITE = new URL('./', import.meta.url);
const PAGES: [string, string][] = [
  ['index.html', '/'],
  ['judge/index.html', '/judge/'],
  ['evidence/index.html', '/evidence/'],
  ['how/index.html', '/how/'],
  ['app/index.html', '/app/'],
  ['og/index.html', '/og/'],
];

describe('link previews', () => {
  for (const [file, url] of PAGES) {
    it(`${file}: the preview is the page's own title and description, with the picture`, () => {
      const html = readFileSync(new URL(file, SITE), 'utf8');
      const title = /<title>([^<]+)<\/title>/.exec(html)![1]!;
      const description = /<meta name="description" content="([^"]+)"/.exec(html)![1]!;
      const out = withOg(html, `/${file}`);
      expect(out).toContain(`<meta property="og:title" content="${title}" />`);
      expect(out).toContain(`<meta property="og:description" content="${description}" />`);
      expect(out).toContain(`<meta property="og:url" content="${SITE_ORIGIN}${url}" />`);
      expect(out).toContain(`<meta property="og:image" content="${SITE_ORIGIN}/art/og.png" />`);
      expect(out).toContain('<meta name="twitter:card" content="summary_large_image" />');
      expect(out).toContain(`<meta name="twitter:image" content="${SITE_ORIGIN}/art/og.png" />`);
      // Every public page says what it is in the words a preview shows.
      expect(description).toContain('Prototype, not for real-world use.');
    });
  }

  it('the dash, served at /dash/, gets the same', () => {
    const html = readFileSync(new URL('../dash/index.html', SITE), 'utf8');
    const out = withOg(html, '/index.html', '/dash');
    expect(out).toContain(`<meta property="og:url" content="${SITE_ORIGIN}/dash/" />`);
    expect(out).toContain('<meta name="twitter:card" content="summary_large_image" />');
  });

  it('a page with no title or no description fails the build instead of shipping an empty preview', () => {
    expect(ogTags('<head></head>', '/x/index.html')).toMatchObject({ ok: false });
    expect(ogTags('<head><title>T</title></head>', '/x/index.html')).toMatchObject({ ok: false });
    expect(() => withOg('<head><title>T</title></head>', '/x/index.html')).toThrow();
    expect(pageUrl('/index.html', '/dash')).toBe(`${SITE_ORIGIN}/dash/`);
  });

  it('the picture is a 1200 by 630 PNG', () => {
    const png = readFileSync(new URL(`public${OG_IMAGE.path}`, SITE));
    expect(png.subarray(0, 8).toString('hex')).toBe('89504e470d0a1a0a');
    expect(png.readUInt32BE(16)).toBe(OG_IMAGE.width);
    expect(png.readUInt32BE(20)).toBe(OG_IMAGE.height);
    expect(png.length).toBeGreaterThan(20_000);
  });
});
