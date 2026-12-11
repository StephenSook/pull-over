import { describe, expect, it } from 'vitest';
import {
  checkBridge,
  confirmBridge,
  defaultBridgeFor,
  differsFromDefault,
  isPrivateHost,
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
  it('rejects a public host', () => {
    expect(checkBridge('http://evil.example.com:8090', DEFAULT).ok).toBe(false);
    expect(checkBridge('https://8.8.8.8:8090', DEFAULT).ok).toBe(false);
    expect(checkBridge('http://192.168.1.5.evil.example.com:8090', DEFAULT).ok).toBe(false);
    expect(checkBridge('http://172.32.0.1:8090', DEFAULT).ok).toBe(false);
  });

  it('rejects a scheme that is not http or https', () => {
    for (const bad of ['javascript:alert(1)', 'file:///etc/passwd', 'ws://192.168.1.5:8090', 'data:text/plain,x', 'ftp://10.0.0.1/']) {
      expect(checkBridge(bad, DEFAULT), bad).toEqual({
        ok: false,
        reason: 'Only http and https addresses are accepted.',
      });
    }
  });

  it('rejects text that is not an address, and an address with credentials', () => {
    expect(checkBridge('not a url', DEFAULT).ok).toBe(false);
    expect(checkBridge('', DEFAULT).ok).toBe(false);
    expect(checkBridge('http://user:pw@192.168.1.5:8090', DEFAULT).ok).toBe(false);
  });

  it('accepts this machine, private and link-local hosts, and tidies the address', () => {
    for (const good of [
      'http://localhost:8090',
      'http://127.0.0.1:8090',
      'http://[::1]:8090',
      'http://10.0.2.2:8090',
      'http://172.16.0.9:8090',
      'http://172.31.255.1:8090',
      'http://192.168.1.5:8090',
      'http://169.254.10.20:8090',
      'http://[fe80::1]:8090',
      'http://[fd12:3456::1]:8090',
      'https://192.168.1.5',
    ]) {
      expect(checkBridge(good, DEFAULT).ok, good).toBe(true);
    }
    expect(checkBridge(' http://192.168.1.5:8090/ ', DEFAULT)).toEqual({ ok: true, url: 'http://192.168.1.5:8090' });
  });

  it('accepts the configured default even when its host is public', () => {
    const publicDefault = defaultBridgeFor('pullover.example.com');
    expect(checkBridge(publicDefault, publicDefault).ok).toBe(true);
    expect(checkBridge('http://other.example.com:8090', publicDefault).ok).toBe(false);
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
    expect(r.proposal).toEqual({ text: 'http://10.0.0.66:8090', check: { ok: true, url: 'http://10.0.0.66:8090' } });
    expect(toStored(r.cfg, r.savedBridge)).not.toContain('10.0.0.66');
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
    expect(toStored(cfg, savedBridge)).not.toContain('10.0.0.66');
    expect(JSON.parse(toStored(cfg, savedBridge))).toMatchObject({ bridge: DEFAULT, mode: 'live' });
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
  });
});
