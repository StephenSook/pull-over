/**
 * "Watch a drive": the real dash renderer playing a replay file.
 * Every caption, label and number here comes from the replay file or its
 * index entry. Swapping the run is a file change, not a code change.
 */
import '../../../shared/dash-view.css';
import { byId, byIdAs, h } from '../../../shared/dom';
import { mountDash } from '../../../shared/render';
import { isPlaceholder, PLACEHOLDER_LABEL, ReplayPlayer, segmentsOf, type ReplayEntry } from '../../../shared/replay';
import { fmtAge, viewOf, wordOf } from '../../../shared/view';
import type { WarningState } from '../../../shared/protocol';
import type { Chrome } from '../motion/chrome';
import { loadReplay, loadReplayIndex } from '../replays';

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

function noteAt(entry: ReplayEntry, tMs: number): string {
  let text = '';
  for (const n of entry.notes ?? []) if (n.t_ms <= tMs) text = n.text;
  return text;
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
  const loaded = await loadReplay(entry);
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
  const player = new ReplayPlayer(loaded.frames);

  for (const seg of segmentsOf(loaded.frames)) {
    const el = h('div', 'seg');
    el.style.flex = `${seg.endMs - seg.startMs} 1 0`;
    el.dataset.tone = toneOf(seg.state);
    el.append(h('span', '', wordOf(seg.state)));
    track.append(el);
  }
  seek.max = String(player.durationMs);

  // A word that does not fit its segment is hidden, never cut: the segment
  // keeps its pattern, and the slider names the state at every position.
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
    const frame = player.frame;
    if (!frame) return;
    const view = viewOf(
      { kind: 'state', obj: frame.obj, sinceMs: player.sinceMs, lastKnown: null },
      { placeholder, recordedSource: frame.recordedSource, origin: entry.origin, replay: true },
    );
    if (!player.playing) view.labels = [...view.labels, player.ended ? 'REPLAY ENDED' : 'PAUSED'];
    dash.update(view);
    const text = noteAt(entry, player.positionMs);
    if (text !== lastNote) {
      lastNote = text;
      note.textContent = text;
    }
    playBtn.textContent = player.playing ? 'Pause' : player.ended ? 'Play again' : 'Play';
    seek.value = String(Math.round(player.positionMs));
    const where = `${fmtAge(player.positionMs)} of ${fmtAge(player.durationMs)}`;
    seek.setAttribute('aria-valuetext', `${where}, ${view.word}`);
    pos.textContent = `${entry.title}: ${where}`;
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
          if (!player.playing && player.positionMs === 0) player.play(performance.now());
        }
      },
      { threshold: 0.6 },
    );
    seen.observe(screen);
  }
}
