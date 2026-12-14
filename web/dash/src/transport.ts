/** Read the event stream and reconnect after a fault or transport close. */
import type { ClientEvent } from '../../shared/client';
import { carriesState, SseParser } from '../../shared/sse';
import { CODE_NEEDED } from './config';

export interface Transport {
  stop(): void;
}

const STALL_MS = 3000;
const RETRY_MIN_MS = 250;
const RETRY_MAX_MS = 2000;

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const done = (): void => {
      clearTimeout(timer);
      signal.removeEventListener('abort', done);
      resolve();
    };
    const timer = setTimeout(done, ms);
    signal.addEventListener('abort', done, { once: true });
  });
}

export function stateUrl(bridge: string, path: string): string {
  return `${bridge.replace(/\/+$/, '')}${path}`;
}

export function streamFault(status: number, contentType: string | null): string | null {
  if (status !== 200) return `The state stream answered ${status}.`;
  const mediaType = contentType?.split(';', 1)[0]?.trim().toLowerCase();
  return mediaType === 'text/event-stream' ? null : 'The car did not send an event stream.';
}

export function connect(bridge: string, onEvent: (e: ClientEvent) => boolean, now: () => number): Transport {
  const stopAll = new AbortController();

  async function run(): Promise<void> {
    let wait = RETRY_MIN_MS;
    while (!stopAll.signal.aborted) {
      const attempt = new AbortController();
      const signal = AbortSignal.any([stopAll.signal, attempt.signal]);
      const aborted = (): boolean => signal.aborted;
      let lastBytes = now();
      let accepted = false;
      let failed = false;
      const fault = (error: string): void => {
        failed = true;
        onEvent({ type: 'fault', error, at: now() });
      };
      const watchdog = setInterval(() => {
        if (now() - lastBytes >= STALL_MS) attempt.abort();
      }, 500);
      try {
        const res = await fetch(stateUrl(bridge, '/state'), {
          signal,
          cache: 'no-store',
          redirect: 'error',
          headers: { Accept: 'text/event-stream' },
        });
        if (!aborted()) {
          const error = streamFault(res.status, res.headers.get('Content-Type'));
          if (error || !res.body) {
            fault(error ?? 'The state response has no body.');
          } else {
            onEvent({ type: 'opened', at: now() });
            const reader = res.body.getReader();
            const parser = new SseParser();
            const decoder = new TextDecoder('utf-8', { fatal: true });
            try {
              while (!failed && !aborted()) {
                const { done, value } = await reader.read();
                if (done || aborted()) break;
                lastBytes = now();
                let chunk: string;
                try {
                  chunk = decoder.decode(value, { stream: true });
                } catch {
                  fault('The state stream contains invalid UTF-8.');
                  break;
                }
                for (const msg of parser.push(chunk)) {
                  const at = now();
                  if (carriesState(msg)) {
                    if (!onEvent({ type: 'state', text: msg.data, at })) {
                      failed = true;
                      break;
                    }
                    accepted = true;
                  } else {
                    onEvent({ type: 'heartbeat', at });
                  }
                }
              }
            } finally {
              reader.releaseLock();
            }
          }
        }
      } catch {
        // A blocked redirect and an unreachable bridge both reject fetch before headers.
        // The reducer times the silence after a transport failure.
      } finally {
        clearInterval(watchdog);
        attempt.abort();
      }
      // eslint-disable-next-line @typescript-eslint/no-unnecessary-condition -- stop() may run during an await
      if (stopAll.signal.aborted) return;
      onEvent({ type: 'closed', at: now() });
      if (accepted && !failed) wait = RETRY_MIN_MS;
      await sleep(wait, stopAll.signal);
      wait = Math.min(wait * 2, RETRY_MAX_MS);
    }
  }

  void run();
  return { stop: () => { stopAll.abort(); } };
}

export interface SettingsAnswer {
  ok: boolean;
  text: string;
}

/** The wait before the one retry of a settings request that the car answered with 429. */
export const BUSY_RETRY_MS = 1000;

/** The car answered 429 twice: it takes no settings requests for a moment after wrong codes. */
export const CAR_BUSY = 'The car is busy. Try again in a second.';

const pause = (ms: number): Promise<void> => new Promise((resolve) => { setTimeout(resolve, ms); });

/**
 * POST /settings is a request, never a command. Returns the car's answer in words.
 *
 * The car can answer 429 for up to a second after wrong codes from any device, even to the right
 * code. Then the request is sent once more after BUSY_RETRY_MS, and a second 429 gives CAR_BUSY.
 * No other answer is asked again: a refused code (401) or a car with no code (403) would only be
 * refused again. `wait` waits before the one retry.
 */
export async function requestSide(
  bridge: string, side: 'left' | 'right', code: string | null, wait: (ms: number) => Promise<void> = pause,
  signal?: AbortSignal,
): Promise<SettingsAnswer> {
  if (!code) return { ok: false, text: CODE_NEEDED };
  const send = (): Promise<Response> => fetch(stateUrl(bridge, '/settings'), {
    method: 'POST',
    ...(signal && { signal }),
    redirect: 'error',
    headers: { Authorization: `Bearer ${code}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ v: 1, side }),
  });
  try {
    let res = await send();
    if (res.status === 429) {
      await wait(BUSY_RETRY_MS);
      signal?.throwIfAborted();
      res = await send();
      if (res.status === 429) return { ok: false, text: CAR_BUSY };
    }
    if (res.status === 401) return { ok: false, text: 'Wrong or missing pairing code' };
    if (res.status === 403) return { ok: false, text: 'This car has no pairing code set' };
    if (res.status !== 202) return { ok: false, text: `The car refused the request (${res.status}).` };
    const body = (await res.json()) as { accepted?: unknown; reason?: unknown };
    const reason = typeof body.reason === 'string' && body.reason !== '' ? `: ${body.reason}` : '';
    if (body.accepted === true) return { ok: true, text: `The car accepted ${side}${reason}.` };
    if (body.accepted === false) return { ok: false, text: `The car refused${reason}.` };
    return { ok: false, text: 'The car sent an answer this screen can not read.' };
  } catch {
    return { ok: false, text: 'No answer from the car.' };
  }
}
