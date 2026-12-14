/** Setup confirms link proposals before using them. Only local car addresses are allowed. */
export const DEFAULT_PORT = 8090;
export const STORE_KEY = 'pullover.dash.v1';
export const CODE_NEEDED = 'Ask the operator for the pairing code and enter it in Setup';

export interface Config {
  mode: 'live' | 'replay';
  bridge: string;
  replay: string;
  theme: 'night' | 'day';
}

const REASONS = {
  invalid_address: 'Enter a valid car address without a user name or password.',
  http_only: 'Use HTTP. The bridge serves no TLS.',
  host_not_allowed: 'Use a loopback, private, link-local or .local address.',
  invalid_code: 'Use one pairing code of 1 to 32 letters, digits or hyphens.',
};

type Refused = { ok: false; reasonId: keyof typeof REASONS; reason: string };
type BridgeCheck = { ok: true; url: string } | Refused;
type PairingCheck = { ok: true; url: string; code: string | null } | Refused;

function refuse(reasonId: Refused['reasonId']): Refused {
  return { ok: false, reasonId, reason: REASONS[reasonId] };
}

export function defaultBridgeFor(pageHost: string): string {
  return `http://${isPrivateHost(pageHost) ? pageHost : 'localhost'}:${DEFAULT_PORT}`;
}

function ipv4Of(host: string): number[] | null {
  const m = /^(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})$/.exec(host);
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
    if (/^fd[0-9a-f]{2}:/.test(v6)) return true; // unique local fd00::/8
  }
  return host.endsWith('.local') && host.length <= 253
    && host.split('.').every((label) => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label));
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

/** The clean URL has no credentials, query or fragment. */
export function checkBridge(input: string): BridgeCheck {
  const text = input.trim();
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(text)?.[1];
  if (scheme && scheme.toLowerCase() !== 'http') return refuse('http_only');
  const authority = /^http:\/\/([^/?#]+)/i.exec(text)?.[1];
  if (!authority || /[\s\\%@]/.test(authority) || Array.from(text).some((char) => char <= ' ' || char === '\\')) {
    return refuse('invalid_address');
  }
  const parts = /^(\[[^\]]+\]|[^:]+)(?::(\d+))?$/.exec(authority);
  if (!parts?.[1]) return refuse('invalid_address');
  const port = Number(parts[2] ?? DEFAULT_PORT);
  if (port < 1 || port > 65535) return refuse('invalid_address');
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return refuse('invalid_address');
  }
  if (!isPrivateHost(parts[1].startsWith('[') ? url.hostname : parts[1])) return refuse('host_not_allowed');
  return { ok: true, url: `http://${url.hostname}:${port}${url.pathname.replace(/\/+$/, '')}` };
}

export function parsePairing(input: string, typedCode?: string): PairingCheck {
  let address = input.trim();
  let codes: string[] = [];
  if (/^pullover:/i.test(address)) {
    let link: URL;
    try {
      link = new URL(address);
    } catch {
      return refuse('invalid_address');
    }
    const nested = link.searchParams.getAll('url');
    if (link.host !== 'pair' || link.username || link.password || link.pathname || nested.length !== 1) {
      return refuse('invalid_address');
    }
    address = nested[0] ?? '';
    codes = link.searchParams.getAll('code');
    if (codes.length !== 1) return refuse('invalid_code');
  }

  const checked = checkBridge(address);
  if (!checked.ok) return checked;
  codes.push(...new URL(address).searchParams.getAll('pair'));
  const code = codes[0] ?? (typedCode === '' ? null : typedCode ?? null);
  if (codes.length > 1 || (code !== null && (code.length === 0 || code.length > 32 || /[^A-Za-z0-9-]/.test(code)))) {
    return refuse('invalid_code');
  }
  return { ...checked, code };
}

export function pairingPayload(url: string, code: string | null): string {
  return code ? `${url}/?pair=${code}` : url;
}

/** A link changes nothing until it is confirmed in Setup. */
export type Proposal = { check: PairingCheck };

export interface Resolved {
  cfg: Config;
  /** The address that may be saved: never one that came from a link. */
  savedBridge: string;
  /** The replay file that may be saved: the one chosen in Setup, never one a link asked for. */
  savedReplay: string;
  savedMode: Config['mode'];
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
        const check = checkBridge(saved.bridge);
        if (check.ok) cfg.bridge = check.url;
      }
      if (typeof saved.replay === 'string') cfg.replay = saved.replay;
      if (saved.theme === 'night' || saved.theme === 'day') cfg.theme = saved.theme;
    }
  } catch {
    // A broken saved value falls back to the defaults above.
  }
  const savedBridge = cfg.bridge;
  const savedReplay = cfg.replay;
  const savedMode = cfg.mode;

  const q = new URLSearchParams(env.search);
  const replay = q.get('replay');
  if (replay !== null) {
    cfg.mode = 'replay';
    // `?replay=1` (or an empty value) asks for the first file in the list,
    // whatever was chosen in Setup before: a link always opens the same run.
    // This is for this page only. What Setup saved stays saved (savedReplay).
    cfg.replay = replay === '' || replay === '1' ? '' : replay;
  }
  const theme = q.get('theme');
  if (theme === 'night' || theme === 'day') cfg.theme = theme;

  // `?bridge=` never changes the address or the mode here. See confirmBridge.
  const asked = q.get('bridge');
  const proposal: Proposal | null =
    asked === null ? null : { check: parsePairing(asked) };

  return { cfg, savedBridge, savedReplay, savedMode, proposal };
}

export type Confirmed =
  | { ok: true; bridge: string; /** False when the address came from a link. */ persist: boolean }
  | Refused;

/**
 * The person at the screen pressed "Use these" in Setup with `input` in the
 * address field. An address that matches the link proposal is used for this
 * page only and is never saved.
 */
export function confirmBridge(input: string, proposal: Proposal | null, defaultBridge: string): Confirmed {
  const check = checkBridge(input.trim() === '' ? defaultBridge : input);
  if (!check.ok) return check;
  const fromLink = proposal?.check.ok === true && sameAddress(proposal.check.url, check.url);
  return { ok: true, bridge: check.url, persist: !fromLink };
}

/**
 * What goes to localStorage. `savedBridge` is never a link-supplied address,
 * and `savedReplay` is the file chosen in Setup, never one a link asked for.
 */
export function toStored(cfg: Config, savedBridge: string, savedReplay: string): string {
  return JSON.stringify({ mode: cfg.mode, bridge: savedBridge, replay: savedReplay, theme: cfg.theme });
}

/** The address is shown on screen whenever it is not the default one. */
export function differsFromDefault(bridge: string, defaultBridge: string): boolean {
  return !sameAddress(bridge, defaultBridge);
}
