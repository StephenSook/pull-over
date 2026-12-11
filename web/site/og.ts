/**
 * Link preview tags (Open Graph and Twitter cards), made from each page's own
 * title and description at build time, so a preview can not say something the
 * page does not. One picture for every page: public/art/og.png.
 */
export const SITE_ORIGIN = 'https://pull-over-web.vercel.app';
export const OG_IMAGE = { path: '/art/og.png', width: 1200, height: 630, alt: 'The Pull Over dash screen, red, under a REPLAY label: SIREN, PULL OVER RIGHT and a large arrow pointing right. Beside it, the same warning in the tall phone layout.' };

function attr(text: string): string {
  return text.replace(/&(?!amp;|#)/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
}

/** The page's address on the site: "/judge/index.html" is "/judge/". */
export function pageUrl(path: string, base = ''): string {
  const clean = `${base}${path}`.replace(/\/{2,}/g, '/').replace(/index\.html$/, '');
  return `${SITE_ORIGIN}${clean.startsWith('/') ? clean : `/${clean}`}`;
}

export type OgResult = { ok: true; tags: string } | { ok: false; error: string };

export function ogTags(html: string, path: string, base = ''): OgResult {
  const title = /<title>([^<]+)<\/title>/.exec(html)?.[1]?.trim();
  const description = /<meta name="description" content="([^"]+)"/.exec(html)?.[1]?.trim();
  if (!title) return { ok: false, error: `${path}: no title to make a link preview from` };
  if (!description) return { ok: false, error: `${path}: no description to make a link preview from` };
  const image = `${SITE_ORIGIN}${OG_IMAGE.path}`;
  const tags = [
    `<meta property="og:type" content="website" />`,
    `<meta property="og:site_name" content="Pull Over" />`,
    `<meta property="og:title" content="${attr(title)}" />`,
    `<meta property="og:description" content="${attr(description)}" />`,
    `<meta property="og:url" content="${pageUrl(path, base)}" />`,
    `<meta property="og:image" content="${image}" />`,
    `<meta property="og:image:width" content="${OG_IMAGE.width}" />`,
    `<meta property="og:image:height" content="${OG_IMAGE.height}" />`,
    `<meta property="og:image:alt" content="${attr(OG_IMAGE.alt)}" />`,
    `<meta name="twitter:card" content="summary_large_image" />`,
    `<meta name="twitter:title" content="${attr(title)}" />`,
    `<meta name="twitter:description" content="${attr(description)}" />`,
    `<meta name="twitter:image" content="${image}" />`,
    `<meta name="twitter:image:alt" content="${attr(OG_IMAGE.alt)}" />`,
  ];
  return { ok: true, tags: tags.join('\n    ') };
}

/** Puts the tags before </head>. A page with no title or description fails the build. */
export function withOg(html: string, path: string, base = ''): string {
  const r = ogTags(html, path, base);
  if (!r.ok) throw new Error(r.error);
  if (!html.includes('</head>')) throw new Error(`${path}: no </head> to put the link preview tags in`);
  return html.replace('</head>', `  ${r.tags}\n  </head>`);
}
