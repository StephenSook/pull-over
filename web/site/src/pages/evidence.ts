/**
 * The evidence page. It loads the committed files and counts every number
 * here, in the browser. With no QNX run log committed it says so and shows
 * no numbers.
 */
import { byId, h } from '../../../shared/dom';
import { isPlaceholder, PLACEHOLDER_LABEL, segmentsOf, type ReplayEntry } from '../../../shared/replay';
import { fmtAge, wordOf } from '../../../shared/view';
import type { WarningState } from '../../../shared/protocol';
import {
  BLOCK_MS,
  countBlocks,
  countCases,
  hex,
  K_BLOCKS,
  LATE_AFTER_BLOCKS,
  LATE_AFTER_MS,
  parseManifest,
  percent,
  timePerState,
  type ManifestLog,
} from '../evidence/compute';
import { repoBlob } from '../links';
import type { Chrome } from '../motion/chrome';
import { loadReplay, loadReplayIndex, REPLAY_DIR } from '../replays';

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
          [`Late blocks (more than ${LATE_AFTER_MS} ms)`, String(r.value.late)],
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
    box.replaceChildren(
      notice(
        'No counted run yet',
        'No pass rate is published until a counted run is committed in a format this page reads. When one is, this page will load it and count its numbers here. It never shows numbers that were typed in.',
      ),
    );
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
  p.append('The same bytes as ', a, ' at commit ', h('span', 'mono', rec.commit.slice(0, 7)), '. Run log: ', b, '.');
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
  const loaded = await loadReplay(entry);
  if (!loaded.ok) {
    card.append(h('p', '', `REPLAY FILE ERROR. ${loaded.reason}`));
    return card;
  }
  if (isPlaceholder(entry)) {
    card.append(h('p', '', 'This file was made by hand to show how the screen behaves. The counts below describe the file. They are not results.'));
  } else {
    card.append(
      h('p', '', 'The dash stream the Mac received from the QNX bridge in one run, as it arrived. The counts below describe this one recording. They are not a pass rate.'),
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
  const rows: Row[] = [['Lines in the file', String(loaded.frames.length)]];
  const segments = segmentsOf(loaded.frames);
  if (isPlaceholder(entry)) {
    rows.push(['Length', fmtAge(loaded.durationMs)]);
    for (const [state, ms] of timePerState(segments)) {
      rows.push([`Time in ${wordOf(state as WarningState)}`, fmtAge(ms)]);
    }
  } else {
    // Times on a recorded stream were taken on QNX under QEMU and would read as
    // QNX timing, so a real run shows counts only.
    rows.push(['State changes', String(Math.max(0, segments.length - 1))]);
    rows.push(['Times SIREN came up', String(segments.filter((s) => s.state === 'SIREN').length)]);
  }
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
    ['Late block', `A block the listener handles more than ${LATE_AFTER_BLOCKS} block periods (${LATE_AFTER_MS} ms) after its stamp.`],
    ['Dropped block', 'A gap in the block numbers the listener sees.'],
    ['Hit', `The warning comes up within ${K_BLOCKS} blocks (${K_BLOCKS * BLOCK_MS} ms) of the labelled start of the siren.`],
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
