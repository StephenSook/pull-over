import { afterEach, expect, it, vi } from 'vitest';
import { CODE_NEEDED } from './config';
import { connect, requestSide, streamFault } from './transport';

afterEach(() => { vi.unstubAllGlobals(); });

it.each([
  { status: 401, text: 'Wrong or missing pairing code' },
  { status: 403, text: 'This car has no pairing code set' },
])('shows the pairing refusal for HTTP $status', async ({ status, text }) => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(new Response(null, { status }));
  vi.stubGlobal('fetch', fetch);
  expect(await requestSide('http://car.local:8090', 'left', 'a-B')).toEqual({ ok: false, text });
});

it('requires HTTP 200 and the event-stream media type', () => {
  expect(streamFault(200, 'Text/Event-Stream; charset=utf-8')).toBeNull();
  expect(streamFault(200, 'text/event-stream-other')).not.toBeNull();
  expect(streamFault(206, 'text/event-stream')).not.toBeNull();
  expect(streamFault(307, 'text/event-stream')).not.toBeNull();
});

it('sends the pairing code only on the POST and refuses redirects', async () => {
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

  fetch.mockRejectedValueOnce(new TypeError('Redirect refused'));
  const receive = vi.fn(() => true);
  const stream = connect(car, receive, () => 0);
  try {
    await vi.waitFor(() => {
      expect(receive).toHaveBeenCalledWith(expect.objectContaining({ type: 'fault' }));
    });
    expect(fetch.mock.lastCall?.[1]?.signal).toBeInstanceOf(AbortSignal);
    expect(fetch).toHaveBeenLastCalledWith(`${car}/state`, {
      signal: fetch.mock.lastCall?.[1]?.signal, cache: 'no-store', redirect: 'error',
      headers: { Accept: 'text/event-stream' },
    });
  } finally {
    stream.stop();
  }
});
