import { describe, expect, it } from 'vitest';
import { carriesState, SseParser } from './sse';

describe('SseParser', () => {
  it('parses a named event with data', () => {
    const p = new SseParser();
    expect(p.push('event: state\ndata: {"v":1}\n\n')).toEqual([{ kind: 'event', event: 'state', data: '{"v":1}' }]);
  });

  it('reports comment lines, which a browser EventSource would hide', () => {
    const p = new SseParser();
    expect(p.push(': hb\n\n')).toEqual([{ kind: 'comment', text: 'hb' }]);
  });

  it('joins chunks split anywhere, including inside \\r\\n', () => {
    const p = new SseParser();
    const out = [...p.push('event: sta'), ...p.push('te\r'), ...p.push('\ndata: a\r\n'), ...p.push('data: b\r\n\r\n')];
    expect(out).toEqual([{ kind: 'event', event: 'state', data: 'a\nb' }]);
  });

  it('defaults the event name to message', () => {
    const p = new SseParser();
    expect(p.push('data: x\n\n')).toEqual([{ kind: 'event', event: 'message', data: 'x' }]);
  });

  it('requires a data field and emits an explicitly empty data field', () => {
    const p = new SseParser();
    expect(p.push('event: state\n\n')).toEqual([]);
    expect(p.push('event: state\ndata:\n\n')).toEqual([{ kind: 'event', event: 'state', data: '' }]);
  });

  it('says which messages carry a state object', () => {
    expect(carriesState({ kind: 'event', event: 'state', data: '{}' })).toBe(true);
    expect(carriesState({ kind: 'event', event: 'message', data: '{}' })).toBe(true);
    expect(carriesState({ kind: 'event', event: 'heartbeat', data: '{}' })).toBe(false);
    expect(carriesState({ kind: 'event', event: 'state', data: '' })).toBe(true);
    expect(carriesState({ kind: 'comment', text: 'hb' })).toBe(false);
  });
});
