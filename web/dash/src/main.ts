import '@fontsource/barlow-condensed/800.css';
import '@fontsource-variable/inter-tight/wght.css';
import './dash.css';
import { renderSVG } from 'uqr';
import {
  initialClient,
  LINK_LOST_AFTER_MS,
  reduce,
  screenOf,
  type ClientEvent,
  type ClientState,
} from '../../shared/client';
import { byId, byIdAs } from '../../shared/dom';
import { mountDash } from '../../shared/render';
import {
  isPlaceholder,
  parseReplay,
  parseReplayIndex,
  ReplayPlayer,
  type ReplayEntry,
} from '../../shared/replay';
import { fmtAge, viewOf, type DashView, type Fact } from '../../shared/view';
import { connect, requestSide, type Transport } from './transport';

const DEFAULT_PORT = 8090;
const REPLAY_DIR = './evidence/replays/';
const STORE_KEY = 'pullover.dash.v1';
const REFRESH_MS = 250;
const ERROR_HOLD_MS = 1000;

interface Config {
  mode: 'live' | 'replay';
  bridge: string;
  replay: string;
  theme: 'night' | 'day';
}

function defaultBridge(): string {
  return `http://${location.hostname || 'localhost'}:${DEFAULT_PORT}`;
}

function loadConfig(): Config {
  const cfg: Config = {
    mode: 'live',
    bridge: defaultBridge(),
    replay: '',
    theme: matchMedia('(prefers-color-scheme: light)').matches ? 'day' : 'night',
  };
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) ?? 'null') as Partial<Config> | null;
    if (saved) {
      if (saved.mode === 'live' || saved.mode === 'replay') cfg.mode = saved.mode;
      if (typeof saved.bridge === 'string' && saved.bridge !== '') cfg.bridge = saved.bridge;
      if (typeof saved.replay === 'string') cfg.replay = saved.replay;
      if (saved.theme === 'night' || saved.theme === 'day') cfg.theme = saved.theme;
    }
  } catch {
    // A broken saved value falls back to the defaults above.
  }
  const q = new URLSearchParams(location.search);
  const bridge = q.get('bridge');
  if (bridge) {
    cfg.bridge = bridge;
    cfg.mode = 'live';
  }
  const replay = q.get('replay');
  if (replay !== null) {
    cfg.mode = 'replay';
    if (replay !== '' && replay !== '1') cfg.replay = replay;
  }
  const theme = q.get('theme');
  if (theme === 'night' || theme === 'day') cfg.theme = theme;
  return cfg;
}

function saveConfig(cfg: Config): void {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(cfg));
  } catch {
    // Private mode: the choice lasts for this page only.
  }
}

const cfg = loadConfig();
const dash = mountDash(byId('screen'));
const detailsList = byId('details-list');
const replayBar = byId('replaybar');
const rpToggle = byIdAs('rp-toggle', HTMLButtonElement);
const rpPos = byId('rp-pos');
const themeBtn = byIdAs('theme', HTMLButtonElement);

let lastView: DashView | null = null;
let extraDetails: Fact[] = [];

function show(view: DashView): void {
  lastView = view;
  dash.update(view);
}

function applyTheme(): void {
  dash.root.dataset.theme = cfg.theme;
  document.documentElement.dataset.theme = cfg.theme;
  themeBtn.textContent = cfg.theme === 'night' ? 'Day' : 'Night';
  themeBtn.setAttribute('aria-label', cfg.theme === 'night' ? 'Switch to day theme' : 'Switch to night theme');
}

// ---- Live mode -------------------------------------------------------------

let transport: Transport | null = null;
let client: ClientState = initialClient(performance.now());
let lostTimer: ReturnType<typeof setTimeout> | undefined;
let resyncTimer: ReturnType<typeof setTimeout> | undefined;

function renderLive(): void {
  const now = performance.now();
  show(viewOf(screenOf(client, now)));
  extraDetails = [
    { k: 'Car address', v: cfg.bridge },
    { k: 'Link', v: client.link },
    { k: 'Link errors', v: String(client.errorCount) },
  ];
}

function onLiveEvent(e: ClientEvent): void {
  client = reduce(client, e);
  clearTimeout(lostTimer);
  // Rule 1 is checked on time, not on the next data: wake up exactly when it is due.
  lostTimer = setTimeout(renderLive, LINK_LOST_AFTER_MS);
  if (client.link === 'ERROR' && resyncTimer === undefined) {
    // Keep LINK ERROR readable, then ask for a clean stream.
    resyncTimer = setTimeout(() => {
      resyncTimer = undefined;
      transport?.resync();
    }, ERROR_HOLD_MS);
  }
  renderLive();
}

function startLive(): void {
  client = initialClient(performance.now());
  transport = connect(cfg.bridge, onLiveEvent, () => performance.now());
  lostTimer = setTimeout(renderLive, LINK_LOST_AFTER_MS);
  renderLive();
}

// ---- Replay mode -----------------------------------------------------------

let player: ReplayPlayer | null = null;
let replayEntry: ReplayEntry | null = null;
let replayIndex: ReplayEntry[] = [];

function replayProblem(word: string, line: string): void {
  show({
    key: `REPLAY_PROBLEM:${word}`,
    tone: 'link',
    shape: 'error',
    word,
    action: null,
    line,
    recall: null,
    labels: ['REPLAY'],
    notices: [],
    facts: [],
    details: [],
    alert: false,
  });
}

function renderReplay(): void {
  if (!player || !replayEntry) return;
  const frame = player.frame;
  if (!frame) return;
  const view = viewOf(
    { kind: 'state', obj: frame.obj, sinceMs: player.sinceMs, lastKnown: null },
    { placeholder: isPlaceholder(replayEntry), recordedSource: frame.recordedSource },
  );
  if (!player.playing) view.labels = [...view.labels, player.ended ? 'REPLAY ENDED' : 'PAUSED'];
  show(view);
  rpToggle.textContent = player.playing ? 'Pause' : 'Play';
  rpPos.textContent = `${fmtAge(player.positionMs)} of ${fmtAge(player.durationMs)}`;
  extraDetails = [
    { k: 'Replay file', v: replayEntry.file },
    { k: 'Recorded source', v: frame.recordedSource },
  ];
}

async function loadIndex(): Promise<ReplayEntry[]> {
  try {
    const res = await fetch(`${REPLAY_DIR}index.json`, { cache: 'no-store' });
    if (!res.ok) return [];
    return parseReplayIndex(await res.json())?.replays ?? [];
  } catch {
    return [];
  }
}

async function startReplay(): Promise<void> {
  replayBar.hidden = false;
  const entry = replayIndex.find((r) => r.file === cfg.replay) ?? replayIndex[0];
  if (!entry) {
    replayProblem('NO REPLAY', 'No replay file is listed.');
    return;
  }
  replayEntry = entry;
  let text: string;
  try {
    const res = await fetch(`${REPLAY_DIR}${entry.file}`, { cache: 'no-store' });
    if (!res.ok) throw new Error(String(res.status));
    text = await res.text();
  } catch {
    replayProblem('NO REPLAY', `Could not load ${entry.file}.`);
    return;
  }
  const parsed = parseReplay(text);
  if (!parsed.ok) {
    const first = parsed.errors[0];
    replayProblem('REPLAY FILE ERROR', first ? `Line ${first.line}: ${first.error}.` : 'The file could not be read.');
    return;
  }
  player = new ReplayPlayer(parsed.frames);
  player.loop = true;
  player.play(performance.now());
  renderReplay();
}

// ---- Shared loop and controls ----------------------------------------------

setInterval(() => {
  if (cfg.mode === 'replay') {
    player?.advance(performance.now());
    renderReplay();
  } else {
    renderLive();
  }
}, REFRESH_MS);

rpToggle.addEventListener('click', () => {
  if (!player) return;
  if (player.playing) player.pause();
  else player.play(performance.now());
  renderReplay();
});
byId('rp-restart').addEventListener('click', () => {
  if (!player) return;
  player.seek(0);
  player.play(performance.now());
  renderReplay();
});

themeBtn.addEventListener('click', () => {
  cfg.theme = cfg.theme === 'night' ? 'day' : 'night';
  saveConfig(cfg);
  applyTheme();
});

function fillDetails(): void {
  const rows = [...(lastView?.details ?? []), ...extraDetails];
  detailsList.replaceChildren();
  for (const f of rows) {
    const dt = document.createElement('dt');
    dt.textContent = f.k;
    const dd = document.createElement('dd');
    dd.textContent = f.v;
    detailsList.append(dt, dd);
  }
}

function isLocalOnly(url: string): boolean {
  try {
    return ['localhost', '127.0.0.1', '[::1]'].includes(new URL(url).hostname);
  } catch {
    return true;
  }
}

function fillPair(): void {
  const url = cfg.bridge;
  byId('qr').innerHTML = renderSVG(url, { border: 2 });
  byId('pair-url').textContent = url;
  byId('pair-hint').hidden = !isLocalOnly(url);
}

const setupForm = byIdAs('setup-form', HTMLFormElement);

function fillSetup(): void {
  const mode = setupForm.elements.namedItem('mode') as RadioNodeList;
  mode.value = cfg.mode;
  (setupForm.elements.namedItem('bridge') as HTMLInputElement).value = cfg.bridge;
  const select = setupForm.elements.namedItem('replay') as HTMLSelectElement;
  select.replaceChildren();
  for (const r of replayIndex) {
    const opt = document.createElement('option');
    opt.value = r.file;
    opt.textContent = isPlaceholder(r) ? `${r.title} (PLACEHOLDER)` : r.title;
    select.append(opt);
  }
  if (replayIndex.length === 0) {
    const opt = document.createElement('option');
    opt.value = '';
    opt.textContent = 'No replay file is listed';
    select.append(opt);
  }
  select.value = cfg.replay || (replayIndex[0]?.file ?? '');
  byId('side-answer').textContent = cfg.mode === 'replay' ? 'A replay has no car to ask.' : '';
  for (const b of document.querySelectorAll<HTMLButtonElement>('[data-side]')) b.disabled = cfg.mode === 'replay';
}

for (const btn of document.querySelectorAll<HTMLButtonElement>('[data-open]')) {
  btn.addEventListener('click', () => {
    const id = btn.dataset.open ?? '';
    if (id === 'details') fillDetails();
    if (id === 'pair') fillPair();
    if (id === 'setup') fillSetup();
    byIdAs(id, HTMLDialogElement).showModal();
  });
}
byId('setup-close').addEventListener('click', () => {
  byIdAs('setup', HTMLDialogElement).close();
});

setupForm.addEventListener('submit', (e) => {
  e.preventDefault();
  const data = new FormData(setupForm);
  cfg.mode = data.get('mode') === 'replay' ? 'replay' : 'live';
  const bridge = data.get('bridge');
  const replay = data.get('replay');
  cfg.bridge = typeof bridge === 'string' && bridge.trim() !== '' ? bridge.trim() : defaultBridge();
  cfg.replay = typeof replay === 'string' ? replay : '';
  saveConfig(cfg);
  // A clean start is the simplest way to be sure no old state is left on screen.
  location.assign(location.pathname);
});

for (const btn of document.querySelectorAll<HTMLButtonElement>('[data-side]')) {
  btn.addEventListener('click', () => {
    const side = btn.dataset.side === 'left' ? 'left' : 'right';
    const out = byId('side-answer');
    out.textContent = 'Asking the car.';
    void requestSide(cfg.bridge, side).then((answer) => {
      out.textContent = answer.text;
    });
  });
}

applyTheme();
void loadIndex().then((list) => {
  replayIndex = list;
  if (cfg.mode === 'replay') void startReplay();
});
if (cfg.mode === 'live') startLive();
