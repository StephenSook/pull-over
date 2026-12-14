import { EventEmitter } from 'node:events';
import { Readable } from 'node:stream';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { parseStateJson } from '../shared/protocol';
import { carriesState, SseParser } from '../shared/sse';

class Reply extends EventEmitter {
  body = '';
  writeHead() { return this; }
  write(text: string) { this.body += text; }
  end(text = '') { this.write(text); }
}

type Handler = (req: Readable, res: Reply) => Promise<void>;
let handle: Handler;
vi.mock('node:http', () => ({
  default: {
    createServer(fn: Handler) {
      handle = fn;
      return { listen: vi.fn() };
    },
  },
}));

beforeEach(async () => {
  vi.resetModules();
  vi.useFakeTimers();
  const script = '../scripts/mock-bridge.mjs';
  await import(script);
});

afterEach(() => { vi.useRealTimers(); });

async function request(url: string, side?: string): Promise<Reply> {
  const req = Readable.from(side ? [JSON.stringify({ v: 1, side })] : []);
  const res = new Reply();
  await handle(Object.assign(req, { url, method: side ? 'POST' : 'GET' }), res);
  return res;
}

function state(text: string) {
  const parsed = parseStateJson(text);
  if (!parsed.ok) throw new Error(parsed.error);
  return parsed.value;
}

function latest(res: Reply) {
  return state(new SseParser().push(res.body).filter(carriesState).at(-1)!.data);
}

it('shares the current object across the stream and snapshot', async () => {
  const stream = await request('/restarting/state');
  await vi.advanceTimersByTimeAsync(650);
  const current = latest(stream);
  expect(current.state).toBe('RESTARTING');
  expect(state((await request('/restarting/state.json')).body)).toEqual(current);
  expect(latest(await request('/restarting/state'))).toEqual(current);
});

it('sends named heartbeats for the current sequence', async () => {
  const stream = await request('/listening/state');
  await vi.advanceTimersByTimeAsync(450);
  expect(new SseParser().push(stream.body).at(-1)).toEqual({
    kind: 'event', event: 'heartbeat', data: JSON.stringify({ v: 1, seq: latest(stream).seq }),
  });
});

it.each(['clearing', 'siren-right', 'restarting'])('refuses side changes during a warning in %s', async (scenario) => {
  const reply = await request(`/${scenario}/settings`, 'left');
  expect(JSON.parse(reply.body)).toMatchObject({ accepted: false });
});

it('publishes accepted changes and keeps them through the next step', async () => {
  const stream = await request('/drive/state');
  await vi.advanceTimersByTimeAsync(1);
  const initial = latest(stream);
  expect(JSON.parse((await request('/drive/settings', 'left')).body)).toMatchObject({ accepted: true });
  const snapshot = state((await request('/drive/state.json')).body);
  expect(snapshot.side).toBe('left');
  expect(snapshot.seq).toBeGreaterThan(initial.seq);
  expect(latest(stream)).toEqual(snapshot);
  await vi.advanceTimersByTimeAsync(3000);
  expect(latest(stream)).toMatchObject({ state: 'SIREN', side: 'left' });
  expect(JSON.parse((await request('/drive/settings', 'right')).body)).toMatchObject({ accepted: false });
});
