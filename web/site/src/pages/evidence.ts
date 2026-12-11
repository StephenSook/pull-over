/**
 * The evidence page. It reads the bundled replay steps and counts their
 * state changes in the browser, and checks their hash when the browser can.
 * The counted QNX runs (PREREG) are documented in the repository, and this
 * page links them rather than retyping their numbers.
 */
import { byId, h } from '../../../shared/dom';
import { isPlaceholder, PLACEHOLDER_LABEL, type ReplayEntry } from '../../../shared/replay';
import { stateRuns } from '../../../shared/steps';
import {
  BLOCK_MS,
  countBlocks,
  countCases,
  hex,
  K_BLOCKS,
  LATE_AFTER_BLOCKS,
  parseManifest,
  percent,
  type ManifestLog,
} from '../evidence/compute';
import { repoBlob } from '../links';

/** The counted QNX runs, at the commit this page's replay comes from. */
const PREREG_README = 'https://github.com/StephenSook/pull-over/blob/8fbab9b73258d85fc11cfcac151471f5480c4f24/evidence/prereg/README.md';
import type { Chrome } from '../motion/chrome';
import { loadReplayIndex, loadSteps, REPLAY_DIR } from '../replays';

const EVIDENCE_DIR = '/evidence/';

type Row = [string, string];

function table(caption: string, rows: Row[]): HTMLElement {
  const wrap = h('div', 'table-wrap');
  const t = h('table', 'numbers');
  t.append(h('caption', 'vh', caption));
  const body = h('tbody', '');
  for (const [k, v] of rows) {
    const tr = h('tr', '');
    const th = h('th', '', k);
    th.scope = 'row';
    tr.append(th, h('td', '', v));
    body.append(tr);
  }
  t.append(body);
  wrap.append(t);
  return wrap;
}

async function sha256Of(text: string): Promise<string | null> {
  try {
    return hex(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
  } catch {
    return null; // Not a secure context: the hash is left out, never guessed.
  }
}

function fileLine(href: string, name: string, sha: string | null): HTMLElement {
  const p = h('p', '');
  const a = h('a', 'link', name);
  a.href = href;
  a.setAttribute('data-plain', '');
  p.append('File: ', a);
  if (sha) p.append(h('br', ''), 'SHA-256, counted here: ', h('span', 'mono', sha));
  return p;
}

function notice(title: string, text: string): HTMLElement {
  const n = h('p', 'notice');
  n.append(h('strong', '', title), text);
  return n;
}

async function logCard(log: ManifestLog): Promise<HTMLElement> {
  const card = h('li', 'card');
  card.append(h('h3', 'card__h', log.title));
  let text: string;
  try {
    const res = await fetch(`${EVIDENCE_DIR}${log.file}`, { redirect: 'error', cache: 'no-cache' });
    if (!res.ok) throw new Error('not found');
    text = await res.text();
  } catch {
    card.append(h('p', '', `LOG FILE MISSING. ${log.file} could not be loaded, so no number is shown.`));
    return card;
  }
  const sha = await sha256Of(text);
  card.append(h('p', '', `Run on: ${log.platform}`), fileLine(`${EVIDENCE_DIR}${log.file}`, log.file, sha));
  if (log.sha256 && sha && log.sha256 !== sha) {
    card.append(h('p', '', 'HASH DOES NOT MATCH. This file is not the one the list names, so no number is shown.'));
    return card;
  }
  if (log.sha256 && sha) card.append(h('p', '', 'The file matches the hash in the list.'));

  if (log.kind === 'blocks') {
    const r = countBlocks(text);
    if (!r.ok) card.append(h('p', '', `LOG FILE ERROR. ${r.error}. No number is shown.`));
    else {
      card.append(
        table(`Counts for ${log.title}`, [
          ['Blocks handled', String(r.value.blocks)],
          [`Late blocks (more than ${LATE_AFTER_BLOCKS} block periods)`, String(r.value.late)],
          ['Dropped blocks', String(r.value.dropped)],
        ]),
      );
    }
  } else {
    const r = countCases(text);
    if (!r.ok) card.append(h('p', '', `LOG FILE ERROR. ${r.error}. No number is shown.`));
    else {
      const v = r.value;
      const rows: Row[] = [
        ['Clips with a siren', String(v.sirenClips)],
        ['Clips with no siren', String(v.noSirenClips)],
        ['Hits', String(v.hits)],
        ['Misses', String(v.misses)],
        ['False alarms', String(v.falseAlarms)],
      ];
      if (v.hitInterval) {
        rows.push([
          'Hits out of siren clips',
          `${v.hits} of ${v.sirenClips}, 95% interval ${percent(v.hitInterval.low)} to ${percent(v.hitInterval.high)}`,
        ]);
      }
      if (v.medianLeadBlocks !== null) rows.push(['Median lead time, in blocks', String(v.medianLeadBlocks)]);
      card.append(table(`Counts for ${log.title}`, rows));
    }
  }
  return card;
}

async function showLogs(): Promise<void> {
  const box = byId('evidence-logs');
  let raw: unknown;
  try {
    const res = await fetch(`${EVIDENCE_DIR}manifest.json`, { redirect: 'error', cache: 'no-cache' });
    if (!res.ok) throw new Error('not found');
    raw = await res.json();
  } catch {
    box.replaceChildren(notice('The list of logs did not load', 'No number is shown.'));
    return;
  }
  const manifest = parseManifest(raw);
  if (!manifest) {
    box.replaceChildren(notice('The list of logs is not valid', 'No number is shown.'));
    return;
  }
  if (manifest.logs.length === 0) {
    const n = notice(
      'The counted runs are in the code',
      'The counted QNX runs (5 conditions, 5 runs each, recorded sound, on the bench) are documented in the repository. This page does not load or recount them yet. ',
    );
    const a = h('a', 'link', 'evidence/prereg/README.md');
    a.href = PREREG_README;
    a.rel = 'noopener';
    n.append(a);
    box.replaceChildren(n);
    return;
  }
  const list = h('ul', 'cards cards--one');
  box.replaceChildren(list);
  for (const log of manifest.logs) list.append(await logCard(log));
}

function sourceLine(entry: ReplayEntry): HTMLElement | null {
  const rec = entry.recorded;
  if (!rec) return null;
  const file = repoBlob(rec.commit, rec.path);
  const log = repoBlob(rec.commit, rec.log);
  if (!file || !log) return null;
  const p = h('p', '');
  const a = h('a', 'link', rec.path);
  a.href = file;
  a.rel = 'noopener';
  const b = h('a', 'link', rec.log);
  b.href = log;
  b.rel = 'noopener';
  p.append('Made from ', a, ' at commit ', h('span', 'mono', rec.commit.slice(0, 7)), ': one step per change on screen, with the recorded times left out. Run log: ', b, '.');
  return p;
}

async function replayCard(entry: ReplayEntry): Promise<HTMLElement> {
  const card = h('li', 'card');
  const row = h('div', 'card__row');
  const chips = h('ul', 'chips');
  chips.append(h('li', 'chip', 'REPLAY'));
  if (isPlaceholder(entry)) chips.append(h('li', 'chip chip--placeholder', PLACEHOLDER_LABEL));
  else if (entry.origin) chips.append(h('li', 'chip', entry.origin));
  row.append(h('h3', 'card__h', entry.title), chips);
  card.append(row);
  const loaded = await loadSteps(entry);
  if (!loaded.ok) {
    card.append(h('p', '', `REPLAY FILE ERROR. ${loaded.reason}`));
    return card;
  }
  if (isPlaceholder(entry)) {
    card.append(h('p', '', 'These steps were made by hand to show how the screen behaves. The counts below describe them. They are not results.'));
  } else {
    card.append(
      h('p', '', 'One QNX run, step by step: the dash stream the Mac received from the QNX bridge, one step per change on screen, in order. The counts below describe this one recording. They are not a pass rate.'),
    );
    const src = sourceLine(entry);
    if (src) card.append(src);
  }
  const sha = await sha256Of(loaded.text);
  card.append(fileLine(`${REPLAY_DIR}${entry.file}`, entry.file, sha));
  if (entry.sha256 && sha && entry.sha256 !== sha) {
    card.append(h('p', '', 'HASH DOES NOT MATCH. This file is not the one the list names, so no count is shown.'));
    return card;
  }
  if (entry.sha256 && sha) card.append(h('p', '', 'The file matches the hash in the list.'));
  if (!sha) card.append(h('p', '', 'This browser could not count the hash, so it is not checked here.'));
  // Counts only: no time is shipped, so none is shown.
  const runs = stateRuns(loaded.steps);
  const rows: Row[] = [
    ['Recorded sequence', `${loaded.steps.length} steps`],
    ['State changes', String(Math.max(0, runs.length - 1))],
    ['Times SIREN came up', String(runs.filter((r) => r.state === 'SIREN').length)],
  ];
  card.append(table(`Counts for ${entry.title}`, rows));
  if (entry.caveats && entry.caveats.length > 0) {
    card.append(h('h4', 'card__sub', 'Known problems in this recording'));
    const ul = h('ul', 'plain');
    for (const c of entry.caveats) ul.append(h('li', '', c));
    card.append(ul);
  }
  return card;
}

async function showReplays(): Promise<void> {
  const list = byId('evidence-replays');
  const index = await loadReplayIndex();
  if (!index || index.length === 0) {
    list.append(h('li', 'card', 'No replay file is listed.'));
    return;
  }
  for (const entry of index) list.append(await replayCard(entry));
}

function showRules(): void {
  const dl = byId('evidence-rules');
  const rules: Row[] = [
    ['Block', `${BLOCK_MS} ms of sound, stamped when the mic writes it.`],
    ['Late block', `A block the listener handles more than ${LATE_AFTER_BLOCKS} block periods after its stamp.`],
    ['Dropped block', 'A gap in the block numbers the listener sees.'],
    ['Hit', `SIREN meets the eight-block test rule: it comes up within ${K_BLOCKS} blocks of the labelled start of the siren.`],
    ['Miss', `No warning within ${K_BLOCKS} blocks of the start, on a clip labelled siren.`],
    ['False alarm', `A warning on a clip labelled no-siren, or more than ${K_BLOCKS} blocks before a labelled start.`],
    ['95% interval', 'A Wilson interval on the count. It is wide when there are few clips.'],
  ];
  for (const [k, v] of rules) dl.append(h('dt', '', k), h('dd', '', v));
}

export async function startEvidence(chrome: Chrome): Promise<void> {
  showRules();
  await Promise.all([showLogs(), showReplays()]);
  chrome.refresh();
}
