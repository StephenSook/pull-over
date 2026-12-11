import { afterEach, expect, it, vi } from 'vitest';
import { initialClient, reduce, screenOf, type ClientEvent } from '../../shared/client';
import { CODE_NEEDED } from './config';
import { CAR_BUSY, connect, requestSide, streamFault } from './transport';

afterEach(() => { vi.unstubAllGlobals(); });

it.each([
  { status: 401, text: 'Wrong or missing pairing code' },
  { status: 403, text: 'This car has no pairing code set' },
])('shows the pairing refusal for HTTP $status', async ({ status, text }) => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(new Response(null, { status }));
  vi.stubGlobal('fetch', fetch);
  expect(await requestSide('http://car.local:8090', 'left', 'a-B')).toEqual({ ok: false, text });
});

it('asks a busy car once more after one second, and never after 401 or 403', async () => {
  const car = 'http://car.local:8090';
  const busy = () => new Response('too many wrong codes; try again in a second', { status: 429 });
  const accepted = () => new Response('{"accepted":true,"reason":"side set to left"}', { status: 202 });
  // answers: what the car sends, in order. One more good answer waits after them: a request too many would take it.
  async function ask(...answers: (() => Response)[]) {
    const fetch = vi.fn<typeof globalThis.fetch>();
    for (const answer of [...answers, accepted]) fetch.mockImplementationOnce(() => Promise.resolve(answer()));
    vi.stubGlobal('fetch', fetch);
    const waits: number[] = [];
    const answer = await requestSide(car, 'left', 'a-B', (ms) => { waits.push(ms); return Promise.resolve(); });
    return { answer, waits, calls: fetch.mock.calls };
  }
  const request = {
    method: 'POST', redirect: 'error',
    headers: { Authorization: 'Bearer a-B', 'Content-Type': 'application/json' },
    body: '{"v":1,"side":"left"}',
  };

  // 429 and then the answer: one wait of one second, the same request again, and the answer counts.
  let run = await ask(busy, accepted);
  expect(run.answer).toEqual({ ok: true, text: 'The car accepted left: side set to left.' });
  expect(run.waits).toEqual([1000]);
  expect(run.calls).toEqual([[`${car}/settings`, request], [`${car}/settings`, request]]);

  // 429 twice: no third request. The words name the cause and what to do.
  run = await ask(busy, busy);
  expect(run.answer).toEqual({ ok: false, text: 'The car is busy. Try again in a second.' });
  expect(run.answer.text).toBe(CAR_BUSY);
  expect(run.waits).toEqual([1000]);
  expect(run.calls).toHaveLength(2);

  // A refused code or a car with no code is never asked again, also when it answers the one retry.
  for (const [status, text] of [[401, 'Wrong or missing pairing code'], [403, 'This car has no pairing code set']] as const) {
    const refused = () => new Response(null, { status });
    run = await ask(refused);
    expect(run.answer).toEqual({ ok: false, text });
    expect(run.waits).toEqual([]);
    expect(run.calls).toHaveLength(1);
    run = await ask(busy, refused);
    expect(run.answer).toEqual({ ok: false, text });
    expect(run.waits).toEqual([1000]);
    expect(run.calls).toHaveLength(2);
  }

  // Any other failure is not retried either.
  run = await ask(() => new Response(null, { status: 500 }));
  expect(run.answer).toEqual({ ok: false, text: 'The car refused the request (500).' });
  expect(run.waits).toEqual([]);
  expect(run.calls).toHaveLength(1);
});

it('waits one second by itself before the retry when no wait is given', async () => {
  vi.useFakeTimers();
  try {
    const fetch = vi.fn<typeof globalThis.fetch>()
      .mockImplementationOnce(() => Promise.resolve(new Response(null, { status: 429 })))
      .mockImplementationOnce(() => Promise.resolve(new Response('{"accepted":true}', { status: 202 })));
    vi.stubGlobal('fetch', fetch);
    const pending = requestSide('http://car.local:8090', 'right', 'a-B');
    await vi.advanceTimersByTimeAsync(999);
    expect(fetch).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect((await pending).ok).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(2);
  } finally {
    vi.useRealTimers();
  }
});

it('requires HTTP 200 and the event-stream media type', () => {
  expect(streamFault(200, 'Text/Event-Stream; charset=utf-8')).toBeNull();
  expect(streamFault(200, 'text/event-stream-other')).not.toBeNull();
  expect(streamFault(206, 'text/event-stream')).not.toBeNull();
  expect(streamFault(307, 'text/event-stream')).not.toBeNull();
});

it('sends the pairing code only on the POST and blocks settings redirects', async () => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(new Response('{"accepted":true}', { status: 202 }));
  vi.stubGlobal('fetch', fetch);
  const car = 'http://car.local:8090';
  expect(await requestSide(car, 'left', null)).toEqual({ ok: false, text: CODE_NEEDED });
  expect(fetch).not.toHaveBeenCalled();
  expect((await requestSide(car, 'left', 'a-B')).ok).toBe(true);
  expect(fetch).toHaveBeenCalledExactlyOnceWith(`${car}/settings`, {
    method: 'POST', redirect: 'error',
    headers: { Authorization: 'Bearer a-B', 'Content-Type': 'application/json' },
    body: '{"v":1,"side":"left"}',
  });
});

it('transitions to LINK LOST when fetch fails before headers', async () => {
  // Browsers report the same failure for blocked redirects and unreachable bridges.
  const fetch = vi.fn<typeof globalThis.fetch>().mockRejectedValue(new TypeError('Failed to fetch'));
  vi.stubGlobal('fetch', fetch);
  const car = 'http://car.local:8090';
  let client = initialClient(0);
  const receive = vi.fn((event: ClientEvent) => {
    client = reduce(client, event);
    return client.link !== 'ERROR';
  });
  const stream = connect(car, receive, () => 0);
  try {
    await vi.waitFor(() => {
      expect(receive).toHaveBeenCalledWith({ type: 'closed', at: 0 });
    });
    expect(screenOf(client, 1499)).toMatchObject({ kind: 'link', link: 'CONNECTING' });
    expect(screenOf(client, 1500)).toMatchObject({ kind: 'link', link: 'LOST', error: null });
    expect(fetch.mock.lastCall?.[1]?.signal).toBeInstanceOf(AbortSignal);
    expect(fetch).toHaveBeenLastCalledWith(`${car}/state`, {
      signal: fetch.mock.lastCall?.[1]?.signal, cache: 'no-store', redirect: 'error',
      headers: { Accept: 'text/event-stream' },
    });
  } finally {
    stream.stop();
  }
});
