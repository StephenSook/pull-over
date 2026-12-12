/**
 * The evidence page. It loads the result rows of the counted QNX runs,
 * checks their hash, and recounts every total in the browser: each run is
 * drawn as a word and a shape per case, and the headline numbers carry a
 * Wilson 95% interval. Outcomes only: no lead, block or time column is
 * shipped, so none is shown. It also reads the bundled replay steps.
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
import {
  compareWithSummary,
  headlineOf,
  parseCountedRuns,
  parseCountedSet,
  parseSummary,
  totalsFor,
  type CaseOutcome,
  type CaseTotals,
  type CountedCase,
  type CountedCondition,
  type CountedRun,
  type CountedSet,
} from '../evidence/counted';
import { laterHash, recountLater, sections } from '../evidence/later';
import { repoBlob } from '../links';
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

type MarkKind = 'hit' | 'miss' | 'alarm' | 'quiet' | 'lost' | 'kept' | 'na';

/** One shape per word, drawn on a 100 grid in the text colour: a result is never shown by colour alone. */
const MARK_SHAPES: Record<MarkKind, string> = {
  hit: '<path d="M16 54l22 22 46-50" fill="none" stroke="currentColor" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>',
  miss: '<path d="M22 22l56 56M78 22L22 78" fill="none" stroke="currentColor" stroke-width="16" stroke-linecap="round"/>',
  alarm:
    '<path d="M50 8l44 80H6z" fill="none" stroke="currentColor" stroke-width="10" stroke-linejoin="round"/><path d="M50 38v24" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><circle cx="50" cy="75" r="6" fill="currentColor"/>',
  quiet: '<circle cx="50" cy="50" r="34" fill="none" stroke="currentColor" stroke-width="13"/>',
  lost: '<path d="M6 50h28M66 50h28" stroke="currentColor" stroke-width="14" stroke-linecap="round"/><path d="M58 22L42 78" stroke="currentColor" stroke-width="9" stroke-linecap="round"/>',
  kept: '<path d="M8 50h84" stroke="currentColor" stroke-width="14" stroke-linecap="round"/>',
  na: '<circle cx="20" cy="50" r="8" fill="currentColor"/><circle cx="50" cy="50" r="8" fill="currentColor"/><circle cx="80" cy="50" r="8" fill="currentColor"/>',
};

interface Mark {
  kind: MarkKind;
  word: string;
}

/** The words for one case of one run. */
export function marksOf(c: CountedCase, o: CaseOutcome, noReference = false): Mark[] {
  const marks: Mark[] = [];
  if (c.hit) {
    if (o.hit === null) marks.push({ kind: 'na', word: 'N/A' });
    else marks.push(o.hit ? { kind: 'hit', word: 'HIT' } : { kind: 'miss', word: 'MISS' });
  }
  if (c.early && o.early === true) marks.push({ kind: 'alarm', word: 'EARLY' });
  if (c.falseAlarms) {
    if (o.falseAlarms === null) marks.push({ kind: 'na', word: 'N/A' });
    else if (o.falseAlarms === 0) marks.push({ kind: 'quiet', word: 'QUIET' });
    else marks.push({ kind: 'alarm', word: `${o.falseAlarms} FALSE ALARM${o.falseAlarms === 1 ? '' : 'S'}` });
  }
  if (c.refLost && o.refLost !== null) {
    if (o.refLost) marks.push({ kind: 'lost', word: 'REF LOST' });
    // With no reference in use there is nothing to lose: say that, not "not lost".
    else marks.push(noReference ? { kind: 'na', word: 'NO REF IN USE' } : { kind: 'kept', word: 'REF NOT LOST' });
  }
  return marks;
}

function markEl(m: Mark): HTMLElement {
  const el = h('span', `mark mark--${m.kind}`);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  svg.innerHTML = MARK_SHAPES[m.kind];
  el.append(svg, h('span', 'mark__w', m.word));
  return el;
}

/** A case's name in one condition: its own, unless the condition says it ran differently there. */
function caseLabel(c: CountedCase, cond: CountedCondition | undefined): string {
  return cond?.caseLabels?.[c.id] ?? c.label;
}

function runTile(run: CountedRun, set: CountedSet): HTMLElement {
  const cond = set.conditions.find((x) => x.id === run.cond);
  const li = h('li', 'run');
  li.append(h('p', 'run__n', `Run ${run.run}`));
  const list = h('ul', 'run__cases');
  set.cases.forEach((c, i) => {
    const o = run.outcomes.find((x) => x.case === c.id)!;
    const row = h('li', 'run__case');
    const n = h('span', 'run__k', String(i + 1));
    n.setAttribute('aria-hidden', 'true');
    row.append(n, h('span', 'vh', `${caseLabel(c, cond)}: `));
    for (const m of marksOf(c, o, cond?.noReference === true)) row.append(markEl(m));
    list.append(row);
  });
  li.append(list);
  return li;
}

function ofText(k: number, n: number): string {
  return n === 0 ? 'n/a' : `${k} of ${n}`;
}

/** One case's totals in one condition, in words. */
export function totalsWords(t: CaseTotals, noReference = false): string {
  const parts: string[] = [];
  if (t.hits) parts.push(t.hits.n === 0 ? 'n/a' : `${ofText(t.hits.k, t.hits.n)} hit`);
  if (t.early && t.early.k > 0) parts.push(`${t.early.k} early`);
  if (t.falseAlarms) parts.push(t.falseAlarms.n === 0 ? 'n/a' : `${t.falseAlarms.count} false alarm${t.falseAlarms.count === 1 ? '' : 's'}`);
  // "No reference in use" only while no run says otherwise: a recorded loss is always counted out loud.
  if (t.refLost && t.refLost.n > 0) {
    parts.push(noReference && t.refLost.k === 0 ? 'no reference in use' : `reference lost in ${ofText(t.refLost.k, t.refLost.n)}`);
  }
  return parts.join(', ');
}

/** The totals of one condition, in words, counted here. */
function conditionTotals(runs: readonly CountedRun[], set: CountedSet, cond: string): HTMLElement {
  const dl = h('dl', 'totals');
  const totals = totalsFor(runs, set.cases, [cond]);
  const condition = set.conditions.find((x) => x.id === cond);
  set.cases.forEach((c, i) => {
    const row = h('div', '');
    const dt = h('dt', '');
    const k = h('span', 'run__k', String(i + 1));
    k.setAttribute('aria-hidden', 'true');
    dt.append(k, caseLabel(c, condition));
    row.append(dt, h('dd', '', totalsWords(totals[i]!, condition?.noReference === true)));
    dl.append(row);
  });
  return dl;
}

async function fetchText(path: string): Promise<string | null> {
  try {
    const res = await fetch(`${EVIDENCE_DIR}${path}`, { redirect: 'error', cache: 'no-cache' });
    return res.ok ? await res.text() : null;
  } catch {
    return null;
  }
}

function sourceLink(set: CountedSet, path: string): HTMLAnchorElement {
  const a = h('a', 'link link--signal', path);
  a.href = repoBlob(set.source.commit, path) ?? '#';
  a.rel = 'noopener';
  return a;
}

/** One file of a set: the copy, its hash counted here against the list, and the file it was made from. */
async function countedFile(set: CountedSet, f: CountedSet['runs'], text: string, from: string, fromSha: string): Promise<{ el: HTMLElement; ok: boolean }> {
  const li = h('li', '');
  const a = h('a', 'link link--signal', f.file.replace(/^counted\//, ''));
  a.href = `${EVIDENCE_DIR}${f.file}`;
  a.setAttribute('data-plain', '');
  const sha = await sha256Of(text);
  li.append(a);
  let ok = true;
  if (!sha) li.append(h('span', 'filecheck', ' This browser could not count the hash, so it is not checked here.'));
  else if (sha !== f.sha256) {
    ok = false;
    li.append(h('span', 'filecheck filecheck--bad', ' HASH DOES NOT MATCH the list.'));
  } else li.append(h('span', 'filecheck', ' matches its SHA-256 in the list, counted here: '), h('span', 'mono', sha));
  const src = h('p', 'filefrom');
  src.append('Made from ', sourceLink(set, from), ' at commit ', h('span', 'mono', set.source.commit.slice(0, 7)), ', SHA-256 ', h('span', 'mono', fromSha), '.');
  li.append(src);
  return { el: li, ok };
}

async function countedSection(set: CountedSet): Promise<HTMLElement> {
  const box = h('article', 'counted');
  box.append(h('h3', 'display display--s counted__h', set.title), h('p', 'counted__lede', set.lede));
  const chips = h('ul', 'chips');
  chips.append(h('li', 'chip', set.sound), h('li', 'chip', 'QNX 8.0 in QEMU, on the bench, not a car'));
  box.append(chips);

  const [runsText, summaryText] = await Promise.all([fetchText(set.runs.file), fetchText(set.summary.file)]);
  if (runsText === null || summaryText === null) {
    box.append(notice('A file did not load', `${runsText === null ? set.runs.file : set.summary.file} could not be loaded, so no number is shown.`));
    return box;
  }
  const files = h('ul', 'files');
  const runsFile = await countedFile(set, set.runs, runsText, set.source.runs, set.source.runsSha256);
  const summaryFile = await countedFile(set, set.summary, summaryText, set.source.summary, set.source.summarySha256);
  files.append(runsFile.el, summaryFile.el);
  if (!runsFile.ok || !summaryFile.ok) {
    box.append(notice('Hash does not match', 'A file is not the one the list names, so no number is shown.'), files);
    return box;
  }
  const parsed = parseCountedRuns(runsText, set);
  if (!parsed.ok) {
    box.append(notice('The run file is not valid', `${parsed.error}. No number is shown.`), files);
    return box;
  }
  const runs = parsed.runs;

  // Headline numbers, each a k of n with its interval.
  const heads = h('ul', 'heads');
  for (const hd of set.headlines) {
    const n = headlineOf(hd, runs, set.cases);
    if (!n) continue;
    const li = h('li', 'head');
    const big = h('p', 'head__n');
    big.append(h('span', 'head__k', String(n.k)), ` of ${n.n}`);
    li.append(h('p', 'head__label', hd.label), big);
    li.append(
      h(
        'p',
        'head__what',
        n.metric === 'hits'
          ? 'runs with a hit'
          : `runs with a false alarm (${n.count ?? 0} false alarm${n.count === 1 ? '' : 's'} in all)`,
      ),
    );
    if (n.interval) li.append(h('p', 'head__ci', `95% interval ${percent(n.interval.low)} to ${percent(n.interval.high)}`));
    heads.append(li);
  }
  box.append(heads);

  // The key: what each number and each word in a tile means.
  const key = h('div', 'gridkey');
  const cases = h('ol', 'gridkey__cases');
  for (const c of set.cases) cases.append(h('li', '', c.label));
  const words = h('ul', 'gridkey__words');
  const legend: [Mark, string][] = [
    [{ kind: 'hit', word: 'HIT' }, `warning within ${K_BLOCKS} blocks of the siren's start`],
    [{ kind: 'miss', word: 'MISS' }, 'no warning in that window'],
    [{ kind: 'quiet', word: 'QUIET' }, 'no warning on the song: the wanted result'],
    [{ kind: 'alarm', word: 'FALSE ALARM' }, "a warning raised by the song's own siren sound"],
    [{ kind: 'lost', word: 'REF LOST' }, "the log said the stereo's signal was lost"],
    [{ kind: 'na', word: 'N/A' }, 'the case did not apply in that run'],
  ];
  if (set.conditions.some((c) => c.noReference)) legend.push([{ kind: 'na', word: 'NO REF IN USE' }, 'the filter was off, so the listener did not use a stereo reference']);
  for (const [m, text] of legend) {
    const li = h('li', '');
    li.append(markEl(m), ` ${text}`);
    words.append(li);
  }
  key.append(h('p', 'gridkey__h', `A run plays up to ${set.cases.length} cases, in this order`), cases, words);
  box.append(key);

  // The grid: one row per condition, one tile per run.
  const summary = parseSummary(summaryText);
  const recount = summary ? compareWithSummary(runs, set, summary) : null;
  // A totals file that can not be read is said out loud: no silent "nothing to compare".
  if (!summary) box.append(notice('The harness totals could not be read', 'The runs below are counted here, but they are not compared with the harness totals.'));
  const grid = h('div', 'rungrid');
  for (const cond of set.conditions) {
    const row = h('section', 'cond');
    const mine = runs.filter((r) => r.cond === cond.id).sort((a, b) => a.run - b.run);
    const headBox = h('div', 'cond__head');
    headBox.append(h('h4', 'cond__h', cond.label), h('p', 'cond__note', cond.note), conditionTotals(runs, set, cond.id));
    const line = recount?.find((l) => l.cond === cond.id);
    if (line && line.compared > 0) {
      const agrees = line.differs.length === 0;
      const p = h('p', `cond__check${agrees ? '' : ' cond__check--bad'}`);
      p.append(markEl(agrees ? { kind: 'hit', word: 'RECOUNT AGREES' } : { kind: 'miss', word: 'RECOUNT DIFFERS' }));
      p.append(agrees ? ' with the test harness totals.' : ` from the test harness totals: ${line.differs.join(', ')}.`);
      headBox.append(p);
    }
    const tiles = h('ol', 'cond__runs');
    for (const r of mine) tiles.append(runTile(r, set));
    row.append(headBox, tiles);
    grid.append(row);
  }
  box.append(grid);

  const about = h('div', 'counted__about');
  about.append(h('h4', 'card__sub', 'The files this was counted from'), files);
  const left = h('p', '');
  left.append(
    `The copies leave out ${set.dropped.length} columns of the source (${set.dropped.join(', ')}): they are times in blocks, taken on QNX under QEMU, and this site shows no time readings. `,
    sourceLink(set, set.source.readme),
    ' says what each run does and where the runs differ from the plan. ',
    sourceLink(set, set.source.rules),
    ' holds the pass rules.',
  );
  about.append(left, h('p', 'counted__platform', `Run on: ${set.platform}.`));
  box.append(about);
  return box;
}

async function showLogs(): Promise<void> {
  const box = byId('evidence-logs');
  let raw: unknown;
  try {
    const res = await fetch(`${EVIDENCE_DIR}manifest.json`, { redirect: 'error', cache: 'no-cache' });
    if (!res.ok) throw new Error('not found');
    raw = await res.json();
  } catch {
    box.replaceChildren(notice('The list of runs did not load', 'No number is shown.'));
    return;
  }
  const manifest = parseManifest(raw);
  if (!manifest) {
    box.replaceChildren(notice('The list of runs is not valid', 'No number is shown.'));
    return;
  }
  if (manifest.counted.length === 0 && manifest.logs.length === 0) {
    box.replaceChildren(notice('No counted run is listed', 'No number is shown.'));
    return;
  }
  const parts: HTMLElement[] = [];
  for (const rawSet of manifest.counted) {
    const set = parseCountedSet(rawSet);
    parts.push(set ? await countedSection(set) : notice('A counted set is not valid', 'Its entry in the list could not be read, so no number is shown for it.'));
  }
  if (manifest.logs.length > 0) {
    const list = h('ul', 'cards cards--one');
    for (const log of manifest.logs) list.append(await logCard(log));
    parts.push(list);
  }
  box.replaceChildren(...parts);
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
  // The recorded stream is not shipped (it holds times), so its hash is said here, next to its link.
  if (rec.sha256) p.append(h('br', ''), 'SHA-256 of the recorded stream: ', h('span', 'mono', rec.sha256));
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
    card.append(h('h4', 'card__sub', 'What to know about this recording'));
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
  // The first file is the one the home page and the dash play. Older ones stay
  // listed, folded into a short bar under it.
  const [first, ...older] = index;
  list.append(await replayCard(first!));
  for (const entry of older) {
    const card = await replayCard(entry);
    card.classList.add('card--bar');
    const fold = h('details', 'fold');
    fold.append(h('summary', '', `Kept for the record: ${entry.title}`));
    fold.append(...Array.from(card.childNodes));
    card.append(fold);
    list.append(card);
  }
}

function showRules(): void {
  const dl = byId('evidence-rules');
  const rules: Row[] = [
    ['Block', `${BLOCK_MS} ms of sound, stamped when the mic writes it.`],
    ['Hit', `SIREN comes up within ${K_BLOCKS} blocks of the labelled start of the siren.`],
    ['Miss', `No warning within ${K_BLOCKS} blocks of the start, on a clip labelled siren.`],
    ['False alarm', `A warning on a clip labelled no-siren, or more than ${K_BLOCKS} blocks before a labelled start.`],
    ['95% interval', 'A Wilson interval on the count. It is wide when there are few runs.'],
    ['Not on this page', `Lead times, and the listener's late and dropped block counters. They are in the run table in the code.`],
  ];
  for (const [k, v] of rules) dl.append(h('dt', '', k), h('dd', '', v));
}

export async function showLater(): Promise<void> {
  const box = byId('later-runs');
  const text = await fetchText('later.json');
  if (text === null) {
    box.replaceChildren(notice('File unavailable. ', 'Could not load the run rows.'));
    return;
  }
  const sha = await sha256Of(text);
  if (!sha) {
    box.replaceChildren(notice('Hash unavailable. ', 'Use the command below to check these runs.'));
    return;
  }
  if (sha !== laterHash) {
    box.replaceChildren(notice('MISMATCH. ', 'The run file changed.'));
    return;
  }
  try {
    const groups = sections(recountLater(JSON.parse(text) as unknown));
    box.replaceChildren(...groups.map(({ title, rows }, i) => {
      const fold = h('details', 'fold');
      fold.open = i === 0;
      fold.append(h('summary', '', `${title} · MATCH`), table(title, rows));
      return fold;
    }));
  } catch {
    box.replaceChildren(notice('MISMATCH. ', 'Check the run rows and totals.'));
  }
}

export async function startEvidence(chrome: Chrome): Promise<void> {
  showRules();
  await Promise.all([showLogs(), showReplays(), showLater()]);
  chrome.refresh();
}
