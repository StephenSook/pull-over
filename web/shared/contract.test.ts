import { expect, it } from 'vitest';
import vectors from '../../docs/contract/vectors.json';
import { streamFault } from '../dash/src/transport';
import { initialClient, reduce, screenOf, type ClientState } from './client';

type Frame = { omit?: string; set?: object; text?: string; after?: string; expect: string };
const frames: Record<string, Frame> = vectors.frames;

function frameText(name: string): string {
  const frame = frames[name];
  if (!frame) throw new Error(`Unknown frame ${name}`);
  if (frame.text !== undefined) return frame.text;
  const raw: Record<string, unknown> = { ...vectors.base_frame, ...frame.set };
  return JSON.stringify(Object.fromEntries(Object.entries(raw).filter(([key]) => key !== frame.omit)));
}

function shown(client: ClientState, at: number): string {
  const screen = screenOf(client, at);
  return screen.kind === 'state' ? 'LIVE' : screen.link;
}

it.each(Object.entries(frames))('checks frame %s', (name, frame) => {
  let client = reduce(initialClient(0), { type: 'opened', at: 0 });
  if (frame.after) client = reduce(client, { type: 'state', text: frameText(frame.after), at: 1 });
  client = reduce(client, { type: 'state', text: frameText(name), at: 2 });
  expect(shown(client, 2)).toBe(frame.expect);
});

it.each(Object.entries(vectors.links))('checks timeline %s', (_, events) => {
  let client = initialClient(0);
  for (const e of events) {
    const at = e.at_ms;
    if ('frame' in e && e.frame !== undefined) {
      client = reduce(client, { type: 'state', text: frameText(e.frame), at });
    } else if ('status' in e || 'content_type' in e) {
      const error = 'status' in e && e.status !== undefined
        ? streamFault(e.status, 'text/event-stream')
        : streamFault(200, e.content_type ?? null);
      if (!error) throw new Error('The bad response was accepted');
      client = reduce(client, { type: 'fault', error, at });
    } else if (e.type === 'open') {
      client = reduce(client, { type: 'opened', at });
    } else if (e.type === 'close') {
      client = reduce(client, { type: 'closed', at });
    } else if (e.type === 'tick' || e.type === 'heartbeat') {
      client = reduce(client, { type: e.type, at });
    } else {
      throw new Error(`Unknown event ${e.type}`);
    }
    expect(shown(client, at), `${e.type} at ${at}`).toBe(e.expect);
  }
});
