/**
 * A small Server-Sent Events parser. The browser's EventSource hides comment
 * lines, and the protocol does not say whether the heartbeat is a comment or
 * a named event, so the dash reads the stream itself and treats every
 * complete line group as proof the link is alive.
 */

export type SseMessage =
  | { kind: 'comment'; text: string }
  | { kind: 'event'; event: string; data: string };

export class SseParser {
  private buffer = '';
  private event = '';
  private data: string[] = [];

  /** Feed decoded text. Returns the messages completed by this chunk. */
  push(chunk: string): SseMessage[] {
    this.buffer += chunk;
    const out: SseMessage[] = [];
    for (;;) {
      const m = /\r\n|\n|\r/.exec(this.buffer);
      if (!m) break;
      // A lone \r at the very end may be the first half of \r\n: wait for more.
      if (m[0] === '\r' && m.index === this.buffer.length - 1) break;
      const line = this.buffer.slice(0, m.index);
      this.buffer = this.buffer.slice(m.index + m[0].length);
      this.line(line, out);
    }
    return out;
  }

  private line(line: string, out: SseMessage[]): void {
    if (line === '') {
      if (this.data.length > 0 || this.event !== '') {
        out.push({ kind: 'event', event: this.event || 'message', data: this.data.join('\n') });
      }
      this.event = '';
      this.data = [];
      return;
    }
    if (line.startsWith(':')) {
      out.push({ kind: 'comment', text: line.slice(1).trim() });
      return;
    }
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'event') this.event = value;
    else if (field === 'data') this.data.push(value);
    // id and retry are not used by protocol v1.
  }
}

/** Event names that carry a state object. Every other message is a heartbeat. */
export function carriesState(msg: SseMessage): msg is { kind: 'event'; event: string; data: string } {
  return msg.kind === 'event' && (msg.event === 'state' || msg.event === 'message') && msg.data !== '';
}
