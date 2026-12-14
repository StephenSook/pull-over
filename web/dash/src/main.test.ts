// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { GOOD } from '../../shared/fixtures';
import { byId } from '../../shared/dom';
import { STORE_KEY } from './config';
import { connect } from './transport';

vi.mock(import('./transport'), async (original) => ({ ...await original(), connect: vi.fn() }));

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  Object.defineProperty(document, 'fonts', { configurable: true, value: { load: vi.fn() } });
  document.body.innerHTML = readFileSync('dash/index.html', 'utf8').split('<body>')[1]!.split('<script')[0]!;
  localStorage.setItem(STORE_KEY, JSON.stringify({ mode: 'live' }));
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ replays: [] })));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
});

function state(name: string, seq: number): void {
  const send = vi.mocked(connect).mock.calls[0]![1];
  send({ type: 'state', text: JSON.stringify({ ...GOOD, state: name, seq }), at: performance.now() });
}

function openDialog(id: string): void {
  document.querySelector<HTMLButtonElement>(`[data-open="${id}"]`)!.click();
}

it.each(['setup', 'pair', 'details'])('keeps %s off an active warning', async (id) => {
  await import('./main');
  state('LISTENING', 1);
  const button = document.querySelector<HTMLButtonElement>(`[data-open="${id}"]`)!;
  const dialog = byId(id) as HTMLDialogElement;
  dialog.showModal();
  expect(dialog.open).toBe(true);
  state('SIREN', 2);
  expect(byId('screen').dataset.alert).toBe('true');
  expect(dialog.open).toBe(false);
  expect(button.disabled).toBe(true);
  state('CLEARING', 3);
  expect(button.disabled).toBe(false);
});

it('updates open Details when the state changes', async () => {
  await import('./main');
  state('NO_SOUND', 1);
  openDialog('details');
  expect(byId('details-list').textContent).toContain('NO_SOUND');
  state('LISTENING', 2);
  expect(byId('details-list').textContent).toContain('LISTENING');
});

it('shows the same timeout in Details before the transport closes', async () => {
  await import('./main');
  state('LISTENING', 1);
  vi.advanceTimersByTime(2000);
  expect(byId('screen').dataset.screen).toBe('LINK_LOST');
  openDialog('details');
  expect(byId('details-list').textContent).toContain('LinkLOST');
});

const replayDir = 'site/public/evidence/replays/';
const index = JSON.parse(readFileSync(replayDir + 'index.json', 'utf8')) as { replays: { file: string }[] };
const first = index.replays[0]!.file;
const second = index.replays[1]!.file;

function selectReplay(file: string): void {
  document.querySelector<HTMLInputElement>('input[value="replay"]')!.checked = true;
  const list = document.querySelector<HTMLSelectElement>('select[name="replay"]')!;
  const option = document.createElement('option');
  option.value = file;
  list.append(option);
  list.value = file;
  byId('setup-form').dispatchEvent(new Event('submit', { cancelable: true }));
}

it.each(['late file', 'late error'])('ignores a %s after another replay starts', async (outcome) => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => { finish = resolve; });
  vi.mocked(fetch).mockResolvedValueOnce(Response.json(index))
    .mockReturnValueOnce(pending)
    .mockResolvedValueOnce(new Response(readFileSync(replayDir + second, 'utf8')));
  await import('./main');
  await vi.advanceTimersByTimeAsync(0);
  state('LISTENING', 1);
  selectReplay(first);
  expect.soft(byId('screen').dataset.screen).toBe('LOADING');
  selectReplay(second);
  await vi.advanceTimersByTimeAsync(0);
  openDialog('details');
  const before = byId('details-list').textContent;
  expect(before).toContain(second);
  const current = byId('screen').dataset.screen;
  finish(outcome === 'late file' ? new Response(readFileSync(replayDir + first, 'utf8')) : Response.error());
  await vi.advanceTimersByTimeAsync(0);
  expect(byId('screen').dataset.screen).toBe(current);
  expect(byId('details-list').textContent).toBe(before);
});

it('saves only the theme when a link temporarily selects replay', async () => {
  history.replaceState(null, '', '?replay=1&theme=night');
  try {
    await import('./main');
    byId('theme').click();
    expect(JSON.parse(localStorage.getItem(STORE_KEY)!)).toMatchObject({ mode: 'live', theme: 'day' });
  } finally {
    history.replaceState(null, '', '/');
  }
});

it('names the next theme without a pressed state', async () => {
  await import('./main');
  const button = byId('theme');
  for (let i = 0; i < 2; i++) {
    expect(button.getAttribute('aria-label')).toBe(`Switch to ${button.textContent.toLowerCase()} theme`);
    expect(button.hasAttribute('aria-pressed')).toBe(false);
    button.click();
  }
});

it('cancels a busy retry when the next side is accepted', async () => {
  await import('./main');
  (byId('setup-code') as HTMLInputElement).value = crypto.randomUUID().slice(0, 16);
  byId('setup-form').dispatchEvent(new Event('submit', { cancelable: true }));
  const sent: string[] = [];
  vi.mocked(fetch).mockImplementation((_url, init) => {
    sent.push((JSON.parse(init?.body as string) as { side: string }).side);
    return Promise.resolve(sent.length === 1
      ? new Response(null, { status: 429 })
      : Response.json({ accepted: true }, { status: 202 }));
  });
  document.querySelector<HTMLButtonElement>('[data-side="left"]')!.click();
  await vi.advanceTimersByTimeAsync(100);
  document.querySelector<HTMLButtonElement>('[data-side="right"]')!.click();
  await vi.advanceTimersByTimeAsync(1000);
  expect(sent).toEqual(['left', 'right']);
  expect(byId('side-answer').textContent).toBe('The car accepted right.');
});
