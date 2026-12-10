import { defineConfig } from 'vite';

// The dash is a static page. It is served next to the bridge in the car, or
// under /dash/ on the site for replays, so every path is relative.
export default defineConfig({
  root: import.meta.dirname,
  base: './',
  // Replay files live in one place: the site's public folder.
  publicDir: '../site/public',
  build: { outDir: 'dist', emptyOutDir: true, target: 'es2022' },
  server: { port: 5174, strictPort: true },
});
