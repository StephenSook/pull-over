/**
 * "Watch a drive": the real dash renderer playing a recorded run, step by
 * step. Every caption, label and word here comes from the step file or its
 * index entry; the recorded times are not shipped, so none is shown.
 */
import '../../../shared/dash-view.css';
import { byId, byIdAs, h } from '../../../shared/dom';
import { mountDash } from '../../../shared/render';
import { isPlaceholder, PLACEHOLDER_LABEL, type ReplayEntry } from '../../../shared/replay';
import { cueAt, stateRuns, StepPlayer, stepObject } from '../../../shared/steps';
import { viewOf, wordOf } from '../../../shared/view';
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

export async function startHome(chrome: Chrome): Promise<void> {
  const screen = byId('drive-screen');
  const note = byId('drive-note');
  const originChip = byId('drive-origin');
  const bar = byId('drive-player');
  const playBtn = byIdAs('drive-play', HTMLButtonElement);
  const track = byId('drive-track');
  const seek = byIdAs('drive-seek', HTMLInputElement);
  const pos = byId('drive-pos');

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

  const dash = mountDash(screen, { announce: false });
  const steps = loaded.steps;
  const player = new StepPlayer(steps);
  const total = steps.length;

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

  let lastNote = '';
  function draw(): void {
    const s = player.step;
    const view = viewOf(
      { kind: 'state', obj: stepObject(s), sinceMs: 0, lastKnown: null },
      { placeholder, recordedSource: s.source, origin: entry.origin, replay: true, sound: s.sound },
    );
    if (!player.playing) view.labels = [...view.labels, player.ended ? 'REPLAY ENDED' : 'PAUSED'];
    dash.update(view);
    const text = cueAt(steps, player.index);
    if (text !== lastNote) {
      lastNote = text;
      note.textContent = text;
    }
    playBtn.textContent = player.playing ? 'Pause' : player.ended ? 'Play again' : 'Play';
    seek.value = String(player.index);
    const where = `Step ${player.index + 1} of ${total}`;
    seek.setAttribute('aria-valuetext', `${where}, ${view.word}`);
    pos.textContent = `${entry.title}: ${where.toLowerCase()}`;
  }
  player.onChange(draw);

  playBtn.addEventListener('click', () => {
    if (player.playing) player.pause();
    else player.play(performance.now());
  });
  seek.addEventListener('input', () => {
    player.seek(Number(seek.value));
  });

  function tick(): void {
    player.advance(performance.now());
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);

  bar.hidden = false;
  draw();
  chrome.refresh();

  // Starts by itself the first time it is on screen, unless motion is reduced.
  if (!chrome.reduced) {
    const seen = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          seen.disconnect();
          if (!player.playing && player.index === 0) player.play(performance.now());
        }
      },
      { threshold: 0.6 },
    );
    seen.observe(screen);
  }
}
