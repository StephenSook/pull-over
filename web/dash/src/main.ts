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
import { isPlaceholder, parseReplayIndex, type ReplayEntry } from '../../shared/replay';
import { parseSteps, StepPlayer, stepObject } from '../../shared/steps';
import { viewOf, type DashView, type Fact } from '../../shared/view';
import {
  CODE_NEEDED,
  confirmBridge,
  defaultBridgeFor,
  differsFromDefault,
  pairingPayload,
  parsePairing,
  resolveConfig,
  STORE_KEY,
  toStored,
  type Config,
} from './config';
import { connect, requestSide, type Transport } from './transport';

const REPLAY_DIR = './evidence/replays/';
const REFRESH_MS = 250;

const DEFAULT_BRIDGE = defaultBridgeFor(location.hostname);

// Fetch the two fonts now, before the first state arrives, so the words do
// not change shape after they are on screen. Nothing waits for this.
void document.fonts.load('800 1em "Barlow Condensed"');
void document.fonts.load('600 1em "Inter Tight Variable"');

function readStored(): string | null {
  try {
    return localStorage.getItem(STORE_KEY);
  } catch {
    return null;
  }
}

const resolved = resolveConfig({
  search: location.search,
  stored: readStored(),
  pageHost: location.hostname,
  prefersLight: matchMedia('(prefers-color-scheme: light)').matches,
});
const cfg: Config = resolved.cfg;
/** A `?bridge=` value waits here until the person at the screen confirms it in Setup. */
const proposal = resolved.proposal;
/** The address that may be written to storage. Never one that came from a link. */
let savedBridge = resolved.savedBridge;
/** The replay file that may be written to storage: the one chosen in Setup, not one a link asked for. */
let savedReplay = resolved.savedReplay;
let savedMode = resolved.savedMode;
let pairingCode: string | null = null;

function saveConfig(): void {
  try {
    localStorage.setItem(STORE_KEY, toStored({ ...cfg, mode: savedMode }, savedBridge, savedReplay));
  } catch {
    // Private mode: the choice lasts for this page only.
  }
}

const dash = mountDash(byId('screen'));
const detailsList = byId('details-list');
const replayBar = byId('replaybar');
const rpToggle = byIdAs('rp-toggle', HTMLButtonElement);
const rpPos = byId('rp-pos');
const themeBtn = byIdAs('theme', HTMLButtonElement);
const addrLine = byId('addr');

let lastView: DashView | null = null;
let extraDetails: Fact[] = [];

const dialogButtons = document.querySelectorAll<HTMLButtonElement>('[data-open]');

function show(view: DashView, details: Fact[] = []): void {
  if (view.alert !== lastView?.alert) {
    if (view.alert) {
      for (const dialog of document.querySelectorAll<HTMLDialogElement>('dialog[open]')) dialog.close();
    }
    for (const button of dialogButtons) button.disabled = view.alert;
  }
  lastView = view;
  extraDetails = details;
  dash.update(view);
  if (byIdAs('details', HTMLDialogElement).open) fillDetails();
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

function renderLive(): void {
  const now = performance.now();
  const screen = screenOf(client, now);
  show(viewOf(screen), [
    { k: 'Bridge address', v: cfg.bridge },
    { k: 'Link', v: screen.kind === 'link' ? screen.link : 'LIVE' },
    { k: 'Link errors', v: String(client.errorCount) },
  ]);
}

function onLiveEvent(e: ClientEvent): boolean {
  client = reduce(client, e);
  clearTimeout(lostTimer);
  // Rule 1 is checked on time, not on the next data: wake up exactly when it is due.
  lostTimer = setTimeout(renderLive, LINK_LOST_AFTER_MS);
  renderLive();
  return !client.failed;
}

function stopLive(): void {
  transport?.stop();
  transport = null;
  clearTimeout(lostTimer);
}

function startLive(): void {
  replayBar.hidden = true;
  client = initialClient(performance.now());
  transport = connect(cfg.bridge, onLiveEvent, () => performance.now());
  lostTimer = setTimeout(renderLive, LINK_LOST_AFTER_MS);
  renderLive();
}

// ---- Replay mode -----------------------------------------------------------

let player: StepPlayer | null = null;
let replayEntry: ReplayEntry | null = null;
let replayIndex: ReplayEntry[] = [];

let loadId = 0;

function replayStatus(word: string, line: string): void {
  const loading = word === 'LOADING';
  replayBar.hidden = true;
  rpPos.textContent = '';
  show({
    key: loading ? word : `REPLAY_PROBLEM:${word}`,
    tone: 'link',
    shape: loading ? 'dots' : 'error',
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
  const s = player.step;
  const view = viewOf(
    { kind: 'state', obj: stepObject(s), sinceMs: 0, lastKnown: null },
    { placeholder: isPlaceholder(replayEntry), recordedSource: s.source, origin: replayEntry.origin, replay: true, sound: s.sound },
  );
  if (!player.playing) view.labels = [...view.labels, player.ended ? 'REPLAY ENDED' : 'PAUSED'];
  show(view, [{ k: 'Replay file', v: replayEntry.file }]);
  rpToggle.textContent = player.playing ? 'Pause' : 'Play';
  // Step by step: the recorded times are not shipped, so the position is a step count.
  rpPos.textContent = `Step ${player.index + 1} of ${player.steps.length}`;
  // The recorded `source` field is not shown raw: in the real run the first
  // objects say LIVE with nothing connected (a known bridge defect). The chips
  // above say what the sound was, from the replay list.
}

async function loadIndex(): Promise<ReplayEntry[]> {
  try {
    const res = await fetch(`${REPLAY_DIR}index.json`, { redirect: 'error', cache: 'no-store' });
    if (!res.ok) return [];
    return parseReplayIndex(await res.json())?.replays ?? [];
  } catch {
    return [];
  }
}

async function startReplay(id: number): Promise<void> {
  replayStatus('LOADING', 'Loading replay.');
  const entry = replayIndex.find((r) => r.file === cfg.replay) ?? replayIndex[0];
  if (!entry) {
    replayStatus('NO REPLAY', 'No replay file is listed.');
    return;
  }
  let text: string;
  try {
    const res = await fetch(`${REPLAY_DIR}${entry.file}`, { redirect: 'error', cache: 'no-store' });
    if (!res.ok) throw new Error(String(res.status));
    text = await res.text();
  } catch {
    if (id === loadId) replayStatus('NO REPLAY', `Could not load ${entry.file}.`);
    return;
  }
  if (id !== loadId) return;
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    replayStatus('REPLAY FILE ERROR', 'The file is not valid JSON.');
    return;
  }
  const parsed = parseSteps(raw);
  if (!parsed.ok) {
    replayStatus('REPLAY FILE ERROR', `${parsed.error}.`);
    return;
  }
  replayEntry = entry;
  replayBar.hidden = false;
  player = new StepPlayer(parsed.steps);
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
  saveConfig();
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
  // A replay has no car behind it: a QR here would point a phone at an
  // address that is not serving this screen. Say so, and show no code.
  const replay = cfg.mode === 'replay';
  byId('pair-replay').hidden = !replay;
  byId('qr').hidden = replay;
  byId('pair-url').hidden = replay;
  byId('qr').innerHTML = replay ? '' : renderSVG(pairingPayload(url, pairingCode), { border: 2 });
  byId('pair-url').textContent = replay ? '' : url;
  byId('pair-code-hint').hidden = replay || pairingCode !== null;
  byId('pair-hint').hidden = replay || !isLocalOnly(url);
}

const setupForm = byIdAs('setup-form', HTMLFormElement);
const setupBridge = byIdAs('setup-bridge', HTMLInputElement);
const setupCode = byIdAs('setup-code', HTMLInputElement);

setupBridge.addEventListener('input', () => { setupCode.value = ''; });

function fillSetup(): void {
  const mode = setupForm.elements.namedItem('mode') as RadioNodeList;
  mode.value = cfg.mode;
  setupBridge.value = cfg.bridge;
  setupCode.value = pairingCode ?? '';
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
  setupError.textContent = '';
  setupNotice.hidden = true;
  byId('side-answer').textContent = cfg.mode === 'replay' ? 'A replay has no car to ask.' : pairingCode ? '' : CODE_NEEDED;
  for (const b of document.querySelectorAll<HTMLButtonElement>('[data-side]')) b.disabled = cfg.mode === 'replay' || !pairingCode;
}

for (const btn of dialogButtons) {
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

const setupError = byId('setup-error');
const setupNotice = byId('setup-notice');

setupForm.addEventListener('submit', (e) => {
  e.preventDefault();
  const data = new FormData(setupForm);
  const bridge = data.get('bridge');
  const replay = data.get('replay');
  const entered = typeof bridge === 'string' ? bridge.trim() : '';
  const typedCode = setupCode.value;
  const checked = parsePairing(entered || DEFAULT_BRIDGE, typedCode);
  if (!checked.ok) {
    setupError.textContent = checked.reason;
    return;
  }
  const confirmed = confirmBridge(checked.url, proposal, DEFAULT_BRIDGE);
  if (!confirmed.ok) {
    setupError.textContent = confirmed.reason;
    return;
  }
  setupError.textContent = '';
  pairingCode = checked.code;
  setupCode.value = '';
  cfg.mode = data.get('mode') === 'replay' ? 'replay' : 'live';
  cfg.bridge = confirmed.bridge;
  // An address that came from a link is used for this page only.
  if (confirmed.persist) savedBridge = confirmed.bridge;
  cfg.replay = typeof replay === 'string' ? replay : '';
  savedReplay = cfg.replay;
  savedMode = cfg.mode;
  saveConfig();
  byIdAs('setup', HTMLDialogElement).close();
  start();
});

let sideRequest: AbortController | undefined;

for (const btn of document.querySelectorAll<HTMLButtonElement>('[data-side]')) {
  btn.addEventListener('click', () => {
    const side = btn.dataset.side === 'left' ? 'left' : 'right';
    const out = byId('side-answer');
    out.textContent = 'Asking the car.';
    sideRequest?.abort();
    sideRequest = new AbortController();
    const { signal } = sideRequest;
    void requestSide(cfg.bridge, side, pairingCode, undefined, signal).then((answer) => {
      if (!signal.aborted) out.textContent = answer.text;
    });
  });
}

/** The address in use is on screen whenever it is not the default one. */
function showAddress(): void {
  const on = cfg.mode === 'live' && differsFromDefault(cfg.bridge, DEFAULT_BRIDGE);
  addrLine.hidden = !on;
  addrLine.textContent = on ? `Bridge address: ${cfg.bridge}` : '';
}

function start(): void {
  sideRequest?.abort();
  stopLive();
  loadId += 1;
  player = null;
  replayEntry = null;
  showAddress();
  if (cfg.mode === 'live') startLive();
  else void startReplay(loadId);
}

/** A link asked for another address: put it in Setup and let the person decide. */
function askAboutProposal(): void {
  if (!proposal || lastView?.alert) return;
  fillSetup();
  if (proposal.check.ok) {
    (setupForm.elements.namedItem('mode') as RadioNodeList).value = 'live';
    setupBridge.value = proposal.check.url;
    setupCode.value = proposal.check.code ?? '';
    setupNotice.textContent =
      'A link asked this screen to use the car address below. It is not in use. Check it, then press Use these.';
  } else {
    setupNotice.textContent = `A link asked for a car address this screen does not accept. ${proposal.check.reason}`;
  }
  setupNotice.hidden = false;
  byIdAs('setup', HTMLDialogElement).showModal();
}

applyTheme();
// Live mode starts at once: it must not wait for the replay list.
if (cfg.mode === 'live') start();
else {
  showAddress();
  replayStatus('LOADING', 'Loading replay.');
}
void loadIndex().then((list) => {
  replayIndex = list;
  if (cfg.mode === 'replay') start();
  askAboutProposal();
});
