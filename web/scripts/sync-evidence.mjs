// Copies the counted runs from the repository's evidence folder into the
// site's public evidence, and writes them into the manifest with their hashes.
//
//   npm run sync:evidence            write the copies and the manifest
//   npm run sync:evidence -- --check fail if the committed copies would change
//
// Input: site/evidence-src/counted.json. For each set it reads the source
// table and totals, checks their SHA-256 against the input (a changed source
// is an error, never a silent update), leaves out the columns listed in
// `drop` (leads and block counts are times in blocks, taken on QNX under
// QEMU, and the site shows no time readings), and refuses a source column
// that is neither read by a case nor listed in `drop`.
//
// This is its own small implementation on purpose: the unit test
// (site/src/evidence/counted.test.ts) makes the same copies with the page's
// TypeScript code and fails if the two disagree.
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = join(WEB, '..');
const PUBLIC = join(WEB, 'site', 'public', 'evidence');
const check = process.argv.includes('--check');

const sha = (buf) => createHash('sha256').update(buf).digest('hex');
const fail = (msg) => {
  console.error(`sync-evidence: ${msg}`);
  process.exit(1);
};

const input = JSON.parse(readFileSync(join(WEB, 'site', 'evidence-src', 'counted.json'), 'utf8'));
if (!Array.isArray(input.sets) || input.sets.length === 0) fail('counted.json lists no set');

const CASE_KEYS = ['hit', 'early', 'falseAlarms', 'refLost'];
const kept = (cases) => ['cond', 'run', ...cases.flatMap((c) => CASE_KEYS.map((k) => c[k]).filter(Boolean))];
const totals = (cases) => ['runs', ...cases.flatMap((c) => CASE_KEYS.map((k) => (c[k] ? (k === 'hit' ? `${c[k]}s` : c[k]) : null)).filter(Boolean))];

function read(path, want) {
  const full = join(REPO, path);
  // The source must be there: a copy made from nothing is not a copy.
  if (!existsSync(full)) fail(`${path} is missing. Run this from a full checkout of the repository.`);
  const buf = readFileSync(full);
  if (sha(buf) !== want) fail(`${path} has SHA-256 ${sha(buf)}, the input says ${want}. A changed source needs a reviewed change to counted.json.`);
  return buf.toString('utf8');
}

function copyRuns(text, set) {
  const lines = text.split(/\r\n|\n|\r/).filter((l) => l.trim() !== '');
  const head = lines[0].split(',');
  const keep = kept(set.cases);
  for (const k of keep) if (!head.includes(k)) fail(`${set.source.runs} has no column ${k}`);
  for (const col of head) if (!keep.includes(col) && !set.drop.includes(col)) fail(`${set.source.runs}: column ${col} is neither kept nor dropped`);
  if (new Set(head).size !== head.length) fail(`${set.source.runs} names a column twice`);
  // The copy's columns are in the cases' order, whatever order the source has them in.
  const idx = keep.map((col) => head.indexOf(col));
  return `${lines.map((line, n) => {
    const cells = line.split(',');
    if (cells.length !== head.length) fail(`${set.source.runs} line ${n + 1}: ${cells.length} cells, the header has ${head.length}`);
    return idx.map((i) => cells[i]).join(',');
  }).join('\n')}\n`;
}

function copySummary(text, set) {
  const keep = totals(set.cases);
  const out = [];
  text.split(/\r\n|\n|\r/).forEach((raw, n) => {
    const line = raw.trimEnd();
    if (line === '') return;
    if (line.startsWith('#')) return void out.push(line);
    const m = /^([^:\s]+): (.*)$/.exec(line);
    if (!m) fail(`${set.source.summary} line ${n + 1}: not a totals line`);
    const fields = new Map();
    for (const kv of m[2].split(/\s+/)) {
      const k = kv.split('=')[0];
      if (fields.has(k)) fail(`${set.source.summary} line ${n + 1}: total ${k} is given twice`);
      if (keep.includes(k)) fields.set(k, kv);
      else if (!set.drop.includes(k)) fail(`${set.source.summary} line ${n + 1}: total ${k} is neither kept nor dropped`);
    }
    // Totals in the cases' order too.
    out.push(`${m[1]}: ${keep.filter((k) => fields.has(k)).map((k) => fields.get(k)).join(' ')}`);
  });
  return `${out.join('\n')}\n`;
}

const changed = [];
function put(path, text) {
  const full = join(PUBLIC, path);
  const now = existsSync(full) ? readFileSync(full, 'utf8') : null;
  if (now === text) return;
  changed.push(path);
  if (check) return;
  mkdirSync(dirname(full), { recursive: true });
  writeFileSync(full, text);
}

const counted = input.sets.map((set) => {
  const runs = copyRuns(read(set.source.runs, set.source.runsSha256), set);
  const summary = copySummary(read(set.source.summary, set.source.summarySha256), set);
  const rows = runs.trim().split('\n').length - 1;
  // A copy with no runs would recount to nothing and look like a pass.
  if (rows < 1) fail(`${set.source.runs}: no runs`);
  put(`counted/${set.id}.runs.csv`, runs);
  put(`counted/${set.id}.summary.txt`, summary);
  console.log(`sync-evidence: ${set.id}: ${rows} runs, columns ${kept(set.cases).join(',')}`);
  return {
    id: set.id,
    title: set.title,
    lede: set.lede,
    platform: set.platform,
    sound: set.sound,
    runs: { file: `counted/${set.id}.runs.csv`, sha256: sha(Buffer.from(runs)) },
    summary: { file: `counted/${set.id}.summary.txt`, sha256: sha(Buffer.from(summary)) },
    source: set.source,
    dropped: set.drop,
    cases: set.cases,
    conditions: set.conditions,
    headlines: set.headlines,
  };
});

const manifestPath = join(PUBLIC, 'manifest.json');
const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
put('manifest.json', `${JSON.stringify({ v: 1, logs: manifest.logs ?? [], counted }, null, 2)}\n`);

if (check && changed.length > 0) fail(`the committed copies are out of date: ${changed.join(', ')}. Run npm run sync:evidence and commit the result.`);
console.log(changed.length === 0 ? 'sync-evidence: the copies are up to date' : `sync-evidence: wrote ${changed.join(', ')}`);
