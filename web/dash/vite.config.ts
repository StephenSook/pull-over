import { defineConfig } from 'vite';
import { withOg } from '../site/og';

// The dash is a static page. It is served next to the bridge in the car, or
// under /dash/ on the site for replays, so every path is relative.
export default defineConfig({
  root: import.meta.dirname,
  base: './',
  // Replay files live in one place: the site's public folder.
  publicDir: '../site/public',
  // The site serves this page at /dash/: its link preview says so.
  plugins: [{ name: 'pull-over-link-previews', transformIndexHtml: { order: 'post', handler: (html, ctx) => withOg(html, ctx.path, '/dash') } }],
  build: { outDir: 'dist', emptyOutDir: true, target: 'es2022' },
  server: { port: 5174, strictPort: true },
});
