import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import { withOg } from './og';

const root = import.meta.dirname;

/**
 * Shared page chrome without a framework: `<!-- include:name page=x -->` is
 * replaced by partials/name.html at build time, so the curtain, the header
 * and the footer are in the HTML from the first paint.
 */
function partials(): Plugin {
  return {
    name: 'pull-over-partials',
    transformIndexHtml: {
      order: 'pre',
      handler(html) {
        return html.replace(/<!--\s*include:([\w-]+)((?:\s+[\w-]+=[\w-]+)*)\s*-->/g, (_all, name: string, args: string) => {
          let part = readFileSync(resolve(root, 'partials', `${name}.html`), 'utf8');
          const vars = Object.fromEntries(
            [...args.matchAll(/([\w-]+)=([\w-]+)/g)].map((m) => [m[1] ?? '', m[2] ?? '']),
          );
          const page = vars.page ?? '';
          part = part.replaceAll(` data-nav="${page}"`, ' aria-current="page"');
          part = part.replace(/ data-nav="[\w-]+"/g, '');
          return part;
        });
      },
    },
  };
}

/** Link preview tags on every page, from the page's own title and description (og.ts). */
function linkPreviews(): Plugin {
  return {
    name: 'pull-over-link-previews',
    transformIndexHtml: {
      order: 'post',
      handler(html, ctx) {
        return withOg(html, ctx.path);
      },
    },
  };
}

export default defineConfig({
  root,
  appType: 'mpa',
  plugins: [partials(), linkPreviews()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    target: 'es2022',
    rolldownOptions: {
      input: {
        home: resolve(root, 'index.html'),
        judge: resolve(root, 'judge/index.html'),
        evidence: resolve(root, 'evidence/index.html'),
        how: resolve(root, 'how/index.html'),
        app: resolve(root, 'app/index.html'),
        og: resolve(root, 'og/index.html'),
      },
    },
  },
  server: { port: 5173, strictPort: true },
});
