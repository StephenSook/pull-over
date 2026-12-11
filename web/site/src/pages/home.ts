/**
 * The home page's live screens: the hero (the car screen and the tall phone
 * layout), "Watch a recorded run" and the frames beside the bench results.
 * Every one is the real dash renderer drawing a step of the shipped replay.
 * Every caption, label and word comes from the step file or its index entry;
 * the recorded times are not shipped, so none is shown.
 */
import '../../../shared/dash-view.css';
import { byId, byIdAs, h } from '../../../shared/dom';
import { mountDash } from '../../../shared/render';
import { isPlaceholder, PLACEHOLDER_LABEL, type ReplayEntry } from '../../../shared/replay';
import { cueAt, indexOfSeq, stateRuns, StepPlayer, stepObject, type Step } from '../../../shared/steps';
import { viewOf, wordOf, type DashView } from '../../../shared/view';
import type { WarningState } from '../../../shared/protocol';
import type { Chrome } from '../motion/chrome';
import { loadReplayIndex, loadSteps } from '../replays';

function toneOf(state: WarningState): string {
  // The same tone the dash uses for this state, so the timeline can not drift from it.
  return viewOf({ kind: 'state', obj: { ...BLANK, state }, sinceMs: 0, lastKnown: null }).tone;
}

const BLANK = {
  v: 1,
  seq: 0,
  boot_id: '',
  state: 'LISTENING',
  since_ms: 0,
  age_ms: 0,
  pattern: 'none',
  trend: 'unknown',
  ref: 'OK',
  ai: 'ON',
  side: 'right',
  source: 'REPLAY',
  procs: {},
  qnx: '',
} as const;

/** One step as the dash draws it. `origin` off leaves only the REPLAY label, for a small screen whose caption says the rest. */
function stepView(s: Step, entry: ReplayEntry, origin = true): DashView {
  return viewOf(
    { kind: 'state', obj: stepObject(s), sinceMs: 0, lastKnown: null },
    {
      placeholder: isPlaceholder(entry),
      recordedSource: s.source,
      ...(origin && entry.origin ? { origin: entry.origin } : {}),
      replay: true,
      sound: s.sound,
    },
  );
}

/** A still frame: the real renderer, one step, no player. */
function frame(root: HTMLElement, s: Step, entry: ReplayEntry, origin = true): void {
  mountDash(root, { announce: false }).update(stepView(s, entry, origin));
}

export async function startHome(chrome: Chrome): Promise<void> {
  const screen = byId('drive-screen');
  const note = byId('drive-note');
  const originChip = byId('drive-origin');
  const bar = byId('drive-player');
  const playBtn = byIdAs('drive-play', HTMLButtonElement);
  const track = byId('drive-track');
  const seek = byIdAs('drive-seek', HTMLInputElement);
  const pos = byId('drive-pos');
  const chapterList = byId('drive-chapters');

  function problem(text: string): void {
    screen.replaceChildren(h('p', 'bezel__wait', text));
  }

  const index = await loadReplayIndex();
  const first = index?.[0];
  if (!first) {
    problem('No replay file is listed.');
    return;
  }
  const entry: ReplayEntry = first;
  const loaded = await loadSteps(entry);
  if (!loaded.ok) {
    problem(loaded.reason);
    return;
  }

  // The chip says what is actually loaded, whatever the static HTML said.
  const placeholder = isPlaceholder(entry);
  if (placeholder) {
    originChip.textContent = PLACEHOLDER_LABEL;
    originChip.classList.add('chip--placeholder');
  } else {
    originChip.textContent = entry.origin ?? '';
  }

  const steps = loaded.steps;
  const total = steps.length;
  // A chapter or poster that names no step of this file is dropped, never guessed.
  const chapters = (entry.chapters ?? [])
    .map((c) => ({ label: c.label, index: indexOfSeq(steps, c.seq) }))
    .filter((c) => c.index >= 0);
  const posterIndex = entry.poster === undefined ? -1 : indexOfSeq(steps, entry.poster);

  // The hero: the poster step on the car screen and in the tall phone layout.
  // Both are mounted in one go, so their alert frames step together.
  // On a narrow window the car screen is small, so it keeps only the REPLAY
  // label: the caption under it says where the run was recorded.
  const posterStep = steps[posterIndex >= 0 ? posterIndex : 0]!;
  const wide = matchMedia('(min-width: 46rem)');
  const heroDash = mountDash(byId('hero-dash'), { announce: false });
  const drawHero = (): void => {
    heroDash.update(stepView(posterStep, entry, wide.matches));
  };
  wide.addEventListener('change', drawHero);
  drawHero();
  frame(byId('hero-phone'), posterStep, entry, false);

  // The frames beside the bench results: the chapter each one names.
  for (const el of document.querySelectorAll<HTMLElement>('[data-chapter]')) {
    const c = chapters[Number(el.dataset.chapter)];
    const s = c ? steps[c.index] : undefined;
    if (s) frame(el, s, entry);
    else el.replaceChildren(h('p', 'bezel__wait', 'This step is not in the replay file.'));
  }

  const dash = mountDash(screen, { announce: false });
  const player = new StepPlayer(steps);
  // Open on the poster step: the warning itself, not the silence before it.
  if (posterIndex >= 0) player.seek(posterIndex);
  let untouched = true;

  // One timeline unit per step: the recorded times are not shipped.
  for (const run of stateRuns(steps)) {
    const el = h('div', 'seg');
    el.style.flex = `${run.steps} 1 0`;
    el.dataset.tone = toneOf(run.state);
    el.append(h('span', '', wordOf(run.state)));
    track.append(el);
  }
  seek.min = '0';
  seek.max = String(total - 1);
  seek.step = '1';

  // A word that does not fit its segment is hidden, never cut: the segment
  // keeps its pattern, and the slider names the state at every step.
  function fitLabels(): void {
    for (const seg of Array.from(track.children)) {
      const word = seg.firstElementChild;
      if (word instanceof HTMLElement) seg.classList.toggle('seg--tight', word.offsetWidth > seg.clientWidth);
    }
  }
  new ResizeObserver(fitLabels).observe(track);
  void document.fonts.ready.then(fitLabels);

  const chapterButtons: HTMLButtonElement[] = [];
  chapters.forEach((c, i) => {
    const li = h('li', '');
    const b = h('button', 'chapter');
    b.type = 'button';
    b.append(h('span', 'chapter__n', String(i + 1)), h('span', 'chapter__label', c.label));
    b.addEventListener('click', () => {
      untouched = false;
      player.pause();
      player.seek(c.index);
    });
    li.append(b);
    chapterList.append(li);
    chapterButtons.push(b);
  });
  chapterList.hidden = chapters.length === 0;

  let lastNote = '';
  function draw(): void {
    const s = player.step;
    const view = stepView(s, entry);
    if (!player.playing) view.labels = [...view.labels, player.ended ? 'REPLAY ENDED' : 'PAUSED'];
    dash.update(view);
    const text = cueAt(steps, player.index);
    if (text !== lastNote) {
      lastNote = text;
      note.textContent = text;
    }
    playBtn.textContent = player.playing ? 'Pause' : untouched || player.ended ? 'Play from the start' : 'Play';
    seek.value = String(player.index);
    const where = `Step ${player.index + 1} of ${total}`;
    seek.setAttribute('aria-valuetext', `${where}, ${view.word}`);
    pos.textContent = `${entry.title}: ${where.toLowerCase()}`;
    // The chapter in force is the last one at or before this step.
    let current = -1;
    chapters.forEach((c, i) => {
      if (c.index <= player.index) current = i;
    });
    chapterButtons.forEach((b, i) => {
      if (i === current) b.setAttribute('aria-current', 'step');
      else b.removeAttribute('aria-current');
    });
  }
  player.onChange(draw);

  playBtn.addEventListener('click', () => {
    if (player.playing) {
      player.pause();
      return;
    }
    // The first Play starts the run at its first step, not at the poster.
    if (untouched) player.seek(0);
    untouched = false;
    player.play(performance.now());
  });
  seek.addEventListener('input', () => {
    untouched = false;
    player.seek(Number(seek.value));
  });

  function tick(): void {
    player.advance(performance.now());
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);

  bar.hidden = false;
  byId('drive-key').hidden = false;
  draw();
  chrome.refresh();
}
