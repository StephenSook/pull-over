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
// The dash uses relative paths, so it keeps its own copy of the art and the
// replay files. Both copies come from site/public in the same build.
cpSync(from, to, { recursive: true });
console.log('copy-dash: site/dist/dash/ written');
