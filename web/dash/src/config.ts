/**
 * Where the dash reads its state from, and who may change that.
 *
 * The dash is a warning display, so a link must never be able to point it at
 * another state source by itself. A `?bridge=` value is only a proposal: the
 * person at the screen confirms it in Setup, it is never saved, and only
 * http(s) addresses on this machine or on a private or link-local network
 * are accepted at all.
 */

export const DEFAULT_PORT = 8090;
export const STORE_KEY = 'pullover.dash.v1';

export interface Config {
  mode: 'live' | 'replay';
  /** The car address in use. */
  bridge: string;
  replay: string;
  theme: 'night' | 'day';
}

export type BridgeCheck = { ok: true; url: string } | { ok: false; reason: string };

export function defaultBridgeFor(pageHost: string): string {
  return `http://${pageHost || 'localhost'}:${DEFAULT_PORT}`;
}

function ipv4Of(host: string): number[] | null {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return null;
  const parts = m.slice(1).map(Number);
  return parts.every((n) => n <= 255) ? parts : null;
}

/** True for this machine and for private or link-local network addresses. */
export function isPrivateHost(hostname: string): boolean {
  const host = hostname.toLowerCase();
  if (host === 'localhost') return true;
  const v4 = ipv4Of(host);
  if (v4) {
    const [a, b] = v4 as [number, number, number, number];
    return (
      a === 127 || // this machine
      a === 10 || // private
      (a === 172 && b >= 16 && b <= 31) || // private
      (a === 192 && b === 168) || // private
      (a === 169 && b === 254) // link-local
    );
  }
  if (host.startsWith('[') && host.endsWith(']')) {
    const v6 = host.slice(1, -1);
    if (v6 === '::1') return true; // this machine
    if (/^fe[89ab][0-9a-f]:/.test(v6)) return true; // link-local fe80::/10
    if (/^f[cd][0-9a-f]{2}:/.test(v6)) return true; // unique local fc00::/7
  }
  return false;
}

function sameAddress(a: string, b: string): boolean {
  try {
    const x = new URL(a);
    const y = new URL(b);
    return x.origin === y.origin && x.pathname.replace(/\/+$/, '') === y.pathname.replace(/\/+$/, '');
  } catch {
    return false;
  }
}

/** Accepts only http(s) addresses on a private, link-local or local host, or the default. */
export function checkBridge(input: string, defaultBridge: string): BridgeCheck {
  const text = input.trim();
  if (text === '') return { ok: false, reason: 'The address is empty.' };
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return { ok: false, reason: 'This is not a web address.' };
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    return { ok: false, reason: 'Only http and https addresses are accepted.' };
  }
  if (url.username !== '' || url.password !== '') {
    return { ok: false, reason: 'An address with a user name or password is not accepted.' };
  }
  const clean = `${url.origin}${url.pathname.replace(/\/+$/, '')}`;
  if (sameAddress(clean, defaultBridge) || isPrivateHost(url.hostname)) return { ok: true, url: clean };
  return {
    ok: false,
    reason: 'Only this machine or a private network address is accepted.',
  };
}

/** A `?bridge=` value. It changes nothing until it is confirmed in Setup. */
export type Proposal = { text: string; check: BridgeCheck };

export interface Resolved {
  cfg: Config;
  /** The address that may be saved: never one that came from a link. */
  savedBridge: string;
  proposal: Proposal | null;
}

export interface Environment {
  search: string;
  /** The raw saved value, or null. */
  stored: string | null;
  pageHost: string;
  prefersLight: boolean;
}

export function resolveConfig(env: Environment): Resolved {
  const defaultBridge = defaultBridgeFor(env.pageHost);
  const cfg: Config = {
    // A dash opened from a public host can not be in a car: it starts in replay.
    mode: env.pageHost === '' || isPrivateHost(env.pageHost) ? 'live' : 'replay',
    bridge: defaultBridge,
    replay: '',
    theme: env.prefersLight ? 'day' : 'night',
  };
  try {
    const saved = JSON.parse(env.stored ?? 'null') as Partial<Config> | null;
    if (saved) {
      if (saved.mode === 'live' || saved.mode === 'replay') cfg.mode = saved.mode;
      if (typeof saved.bridge === 'string') {
        const check = checkBridge(saved.bridge, defaultBridge);
        if (check.ok) cfg.bridge = check.url;
      }
      if (typeof saved.replay === 'string') cfg.replay = saved.replay;
      if (saved.theme === 'night' || saved.theme === 'day') cfg.theme = saved.theme;
    }
  } catch {
    // A broken saved value falls back to the defaults above.
  }
  const savedBridge = cfg.bridge;

  const q = new URLSearchParams(env.search);
  const replay = q.get('replay');
  if (replay !== null) {
    cfg.mode = 'replay';
    if (replay !== '' && replay !== '1') cfg.replay = replay;
  }
  const theme = q.get('theme');
  if (theme === 'night' || theme === 'day') cfg.theme = theme;

  // `?bridge=` never changes the address or the mode here. See confirmBridge.
  const asked = q.get('bridge');
  const proposal: Proposal | null =
    asked === null ? null : { text: asked, check: checkBridge(asked, defaultBridge) };

  return { cfg, savedBridge, proposal };
}

export type Confirmed =
  | { ok: true; bridge: string; /** False when the address came from a link. */ persist: boolean }
  | { ok: false; reason: string };

/**
 * The person at the screen pressed "Use these" in Setup with `input` in the
 * address field. An address that matches the link proposal is used for this
 * page only and is never saved.
 */
export function confirmBridge(input: string, proposal: Proposal | null, defaultBridge: string): Confirmed {
  const check = checkBridge(input.trim() === '' ? defaultBridge : input, defaultBridge);
  if (!check.ok) return check;
  const fromLink = proposal?.check.ok === true && sameAddress(proposal.check.url, check.url);
  return { ok: true, bridge: check.url, persist: !fromLink };
}

/** What goes to localStorage. `savedBridge` is never a link-supplied address. */
export function toStored(cfg: Config, savedBridge: string): string {
  return JSON.stringify({ mode: cfg.mode, bridge: savedBridge, replay: cfg.replay, theme: cfg.theme });
}

/** The address is shown on screen whenever it is not the default one. */
export function differsFromDefault(bridge: string, defaultBridge: string): boolean {
  return !sameAddress(bridge, defaultBridge);
}
