/** The example object from docs/STATE-PROTOCOL.md, for tests. */
export const GOOD = {
  v: 1,
  seq: 1042,
  boot_id: 'b7f3c2a1',
  state: 'SIREN',
  since_ms: 1830,
  age_ms: 64,
  pattern: 'wail',
  trend: 'closer',
  ref: 'OK',
  ai: 'ON',
  side: 'right',
  source: 'LIVE',
  procs: { mic: 12345, listener: 12350, pullover: 12351, classifier: 12360, tunes: 12370 },
  qnx: 'QNX qnxqemu 8.0.0 x86_64',
} as const;
