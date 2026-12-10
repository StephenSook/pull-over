// Puts the built dash under the built site at /dash/, so a judge can open
// the real dash screen in replay mode from the site.
import { cpSync, existsSync, rmSync } from 'node:fs';

const from = new URL('../dash/dist/', import.meta.url);
const to = new URL('../site/dist/dash/', import.meta.url);

if (!existsSync(from)) {
  console.error('copy-dash: dash/dist is missing. Run the dash build first.');
  process.exit(1);
}
if (!existsSync(new URL('../site/dist/', import.meta.url))) {
  console.error('copy-dash: site/dist is missing. Run the site build first.');
  process.exit(1);
}
rmSync(to, { recursive: true, force: true });
// The site already serves art and evidence: the copy keeps only the dash's own files.
cpSync(from, to, {
  recursive: true,
  filter: (src) => !/\/dash\/dist\/(art|evidence)(\/|$)/.test(src),
});
console.log('copy-dash: site/dist/dash/ written');
