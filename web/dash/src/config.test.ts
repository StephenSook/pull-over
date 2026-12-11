import vectors from '../../../docs/contract/vectors.json';
import { describe, expect, it } from 'vitest';
import {
  checkBridge,
  confirmBridge,
  defaultBridgeFor,
  differsFromDefault,
  isPrivateHost,
  pairingPayload,
  parsePairing,
  resolveConfig,
  toStored,
  type Environment,
} from './config';

const DEFAULT = defaultBridgeFor('localhost');
const env = (over: Partial<Environment> = {}): Environment => ({
  search: '',
  stored: null,
  pageHost: 'localhost',
  prefersLight: false,
  ...over,
});

describe('checkBridge', () => {
  it.each(vectors.addresses)('checks $input', ({ input, expect: expected }) => {
    const result = checkBridge(input);
    if ('reason' in expected) {
      expect(result).toMatchObject({ ok: false, reasonId: expected.reason });
    } else {
      expect(result.ok).toBe(true);
    }
  });

  it('uses a private fallback when the page host is public', () => {
    expect(defaultBridgeFor('pullover.example.com')).toBe(DEFAULT);
  });

  it('knows which hosts are private', () => {
    expect(isPrivateHost('LOCALHOST')).toBe(true);
    expect(isPrivateHost('localhost.evil.example.com')).toBe(false);
    expect(isPrivateHost('11.0.0.1')).toBe(false);
    expect(isPrivateHost('[2001:db8::1]')).toBe(false);
  });
});

describe('a ?bridge= link is only a proposal', () => {
  it('does not change the address, does not switch to live, and is not saved', () => {
    const stored = JSON.stringify({ mode: 'replay', bridge: 'http://192.168.1.5:8090', replay: '', theme: 'night' });
    const r = resolveConfig(env({ search: '?bridge=http://10.0.0.66:8090', stored }));
    expect(r.cfg.mode).toBe('replay');
    expect(r.cfg.bridge).toBe('http://192.168.1.5:8090');
    expect(r.proposal).toEqual({ check: { ok: true, url: 'http://10.0.0.66:8090', code: null } });
    expect(toStored(r.cfg, r.savedBridge, r.savedReplay)).not.toContain('10.0.0.66');
  });

  it('with nothing saved, the default address stays in use until Setup confirms', () => {
    const r = resolveConfig(env({ search: '?bridge=http://10.0.0.66:8090' }));
    expect(r.cfg.bridge).toBe(DEFAULT);
    expect(differsFromDefault(r.cfg.bridge, DEFAULT)).toBe(false);
  });

  it('a rejected proposal carries its reason and can not be confirmed', () => {
    const r = resolveConfig(env({ search: '?bridge=https://evil.example.com/state' }));
    expect(r.cfg.bridge).toBe(DEFAULT);
    expect(r.proposal?.check.ok).toBe(false);
    expect(confirmBridge('https://evil.example.com/state', r.proposal, DEFAULT).ok).toBe(false);
  });

  it('confirm then connect: the confirmed link address is used, and never saved', () => {
    const r = resolveConfig(env({ search: '?bridge=http://10.0.0.66:8090/' }));
    const c = confirmBridge('http://10.0.0.66:8090', r.proposal, DEFAULT);
    expect(c).toEqual({ ok: true, bridge: 'http://10.0.0.66:8090', persist: false });
    if (!c.ok) return;
    // The dash connects to c.bridge; what it saves keeps the old address.
    const cfg = { ...r.cfg, mode: 'live' as const, bridge: c.bridge };
    const savedBridge = c.persist ? c.bridge : r.savedBridge;
    expect(cfg.bridge).toBe('http://10.0.0.66:8090');
    expect(differsFromDefault(cfg.bridge, DEFAULT)).toBe(true);
    expect(toStored(cfg, savedBridge, '')).not.toContain('10.0.0.66');
    expect(JSON.parse(toStored(cfg, savedBridge, ''))).toMatchObject({ bridge: DEFAULT, mode: 'live' });
  });

  it('an address typed in Setup (not from a link) may be saved', () => {
    const r = resolveConfig(env({ search: '?bridge=http://10.0.0.66:8090' }));
    expect(confirmBridge('http://192.168.4.1:8090', r.proposal, DEFAULT)).toEqual({
      ok: true,
      bridge: 'http://192.168.4.1:8090',
      persist: true,
    });
    expect(confirmBridge('http://192.168.4.1:8090', null, DEFAULT)).toMatchObject({ persist: true });
  });

  it('an empty Setup field means the default address', () => {
    expect(confirmBridge('  ', null, DEFAULT)).toEqual({ ok: true, bridge: DEFAULT, persist: true });
  });
});

describe('saved values and defaults', () => {
  it('a saved address that is no longer acceptable is dropped', () => {
    const stored = JSON.stringify({ mode: 'live', bridge: 'http://evil.example.com:8090' });
    expect(resolveConfig(env({ stored })).cfg.bridge).toBe(DEFAULT);
  });

  it('a broken saved value falls back to defaults', () => {
    expect(resolveConfig(env({ stored: '{oops' })).cfg).toMatchObject({ mode: 'live', bridge: DEFAULT });
  });

  it('a dash opened from a public host starts in replay', () => {
    expect(resolveConfig(env({ pageHost: 'pullover.example.com' })).cfg.mode).toBe('replay');
    expect(resolveConfig(env({ pageHost: '192.168.1.5' })).cfg.mode).toBe('live');
  });

  it('?replay switches to replay and names a file; ?theme sets the theme', () => {
    const r = resolveConfig(env({ search: '?replay=run-01.jsonl&theme=day' }));
    expect(r.cfg).toMatchObject({ mode: 'replay', replay: 'run-01.jsonl', theme: 'day' });
    expect(resolveConfig(env({ search: '?replay=1' })).cfg).toMatchObject({ mode: 'replay', replay: '' });
    // A file chosen in Setup earlier does not change what a ?replay=1 link plays: it is always the first file.
    const saved = JSON.stringify({ mode: 'replay', bridge: 'http://192.168.1.5:8090', replay: 'older-run.steps.json', theme: 'night' });
    expect(resolveConfig(env({ search: '?replay=1', stored: saved })).cfg.replay).toBe('');
    expect(resolveConfig(env({ search: '', stored: saved })).cfg.replay).toBe('older-run.steps.json');
    // The link changes this page only. Saving afterwards (the theme button does) keeps what Setup chose.
    const linked = resolveConfig(env({ search: '?replay=1', stored: saved }));
    expect(linked.savedReplay).toBe('older-run.steps.json');
    expect(JSON.parse(toStored(linked.cfg, linked.savedBridge, linked.savedReplay))).toMatchObject({ replay: 'older-run.steps.json' });
    const named = resolveConfig(env({ search: '?replay=other.steps.json', stored: saved }));
    expect(named.cfg.replay).toBe('other.steps.json');
    expect(JSON.parse(toStored(named.cfg, named.savedBridge, named.savedReplay))).toMatchObject({ replay: 'older-run.steps.json' });
  });
});

describe('pairing contract', () => {
  it.each(vectors.pairing)('parses $input', ({ input, expect: expected }) => {
    const result = parsePairing(input);
    if ('reason' in expected) {
      expect(result).toMatchObject({ ok: false, reasonId: expected.reason });
    } else {
      expect(result).toEqual({ ok: true, ...expected });
    }
  });

  it('puts the code in the QR, while keeping the saved address clean', () => {
    const url = 'http://car.local:8090';
    expect(pairingPayload(url, null)).toBe(url);
    const qr = pairingPayload(url, 'a-B');
    expect(qr).toBe(`${url}/?pair=a-B`);
    const r = resolveConfig(env({ search: `?bridge=${encodeURIComponent(qr)}` }));
    expect(r.proposal?.check).toEqual({ ok: true, url, code: 'a-B' });
    expect(toStored(r.cfg, r.savedBridge, r.savedReplay)).not.toContain('a-B');
  });
});
