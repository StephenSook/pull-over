/**
 * Reads the state stream from the QNX bridge. Any bytes that arrive count as
 * a heartbeat; `state` events carry a state object. The reducer in
 * shared/client.ts decides what the screen shows.
 */
import type { ClientEvent } from '../../shared/client';
import { carriesState, SseParser } from '../../shared/sse';

export interface Transport {
  stop(): void;
  /** Drop the stream and connect again (used after bad data). */
  resync(): void;
}

const STALL_MS = 3000;
const RETRY_MIN_MS = 250;
const RETRY_MAX_MS = 2000;

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const t = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => {
      clearTimeout(t);
      resolve();
    });
  });
}

export function stateUrl(bridge: string, path: string): string {
  return `${bridge.replace(/\/+$/, '')}${path}`;
}

export function connect(bridge: string, onEvent: (e: ClientEvent) => void, now: () => number): Transport {
  const stopAll = new AbortController();
  let attempt: AbortController | null = null;

  async function once(emit: (e: ClientEvent) => void, signal: AbortSignal): Promise<void> {
    // The latest state first, so a heartbeat-only stream still has a state.
    try {
      const snap = await fetch(stateUrl(bridge, '/state.json'), { signal, cache: 'no-store' });
      if (snap.ok) emit({ type: 'state', text: await snap.text(), at: now() });
    } catch {
      // The stream below reports the link; a missing snapshot is not an error.
    }
    const res = await fetch(stateUrl(bridge, '/state'), {
      signal,
      cache: 'no-store',
      headers: { Accept: 'text/event-stream' },
    });
    if (!res.ok || !res.body) throw new Error(`stream answered ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    const parser = new SseParser();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      for (const msg of parser.push(decoder.decode(value, { stream: true }))) {
        if (carriesState(msg)) emit({ type: 'state', text: msg.data, at: now() });
        else emit({ type: 'heartbeat', at: now() });
      }
    }
  }

  async function run(): Promise<void> {
    let wait = RETRY_MIN_MS;
    while (!stopAll.signal.aborted) {
      const mine = new AbortController();
      attempt = mine;
      const signal = AbortSignal.any([stopAll.signal, mine.signal]);
      let lastBytes = now();
      const emit = (e: ClientEvent): void => {
        lastBytes = now();
        wait = RETRY_MIN_MS;
        onEvent(e);
      };
      // A stream that stays open but silent is dropped and opened again.
      const watchdog = setInterval(() => {
        if (now() - lastBytes > STALL_MS) mine.abort();
      }, 500);
      try {
        await once(emit, signal);
      } catch {
        // Fall through to reconnect.
      }
      clearInterval(watchdog);
      // eslint-disable-next-line @typescript-eslint/no-unnecessary-condition -- stop() may run during the await above
      if (stopAll.signal.aborted) return;
      onEvent({ type: 'closed', at: now() });
      await sleep(wait, stopAll.signal);
      wait = Math.min(wait * 2, RETRY_MAX_MS);
    }
  }

  void run();

  return {
    stop: () => {
      stopAll.abort();
    },
    resync: () => {
      attempt?.abort();
    },
  };
}

export interface SettingsAnswer {
  ok: boolean;
  text: string;
}

/** POST /settings is a request, never a command. Returns the car's answer in words. */
export async function requestSide(bridge: string, side: 'left' | 'right'): Promise<SettingsAnswer> {
  try {
    const res = await fetch(stateUrl(bridge, '/settings'), {
      method: 'POST',
      // text/plain keeps this a simple request, so the bridge needs no preflight handler.
      headers: { 'Content-Type': 'text/plain;charset=UTF-8' },
      body: JSON.stringify({ v: 1, side }),
    });
    const body = (await res.json()) as { accepted?: unknown; reason?: unknown };
    const reason = typeof body.reason === 'string' && body.reason !== '' ? `: ${body.reason}` : '';
    if (body.accepted === true) return { ok: true, text: `The car accepted ${side}${reason}.` };
    if (body.accepted === false) return { ok: false, text: `The car refused${reason}.` };
    return { ok: false, text: 'The car sent an answer this screen can not read.' };
  } catch {
    return { ok: false, text: 'No answer from the car.' };
  }
}
