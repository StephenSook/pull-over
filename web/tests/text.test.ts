/**
 * Text rules for everything a person can read from web/:
 * no em dashes, en dashes or curly quotes, and the two honesty lines are on
 * every public surface.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';
import { CODE_NEEDED } from '../dash/src/config';

const WEB = join(import.meta.dirname, '..');
const SKIP = new Set(['node_modules', 'dist', '.vite', 'package-lock.json']);
const TEXT = /\.(ts|mjs|js|json|jsonl|html|css|svg|md)$/;

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (SKIP.has(name)) continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (TEXT.test(name)) out.push(path);
  }
  return out;
}

// Built from code points so this file passes its own rule.
const BANNED: [string, string][] = [
  [String.fromCodePoint(0x2014), 'em dash'],
  [String.fromCodePoint(0x2013), 'en dash'],
  [String.fromCodePoint(0x2018), 'curly quote'],
  [String.fromCodePoint(0x2019), 'curly quote'],
  [String.fromCodePoint(0x201c), 'curly quote'],
  [String.fromCodePoint(0x201d), 'curly quote'],
];

const files = walk(WEB);

describe('text rules', () => {
  it('walks the real tree', () => {
    // A scan that walks nothing would pass in the same words.
    expect(files.length).toBeGreaterThanOrEqual(40);
    expect(files.some((f) => f.endsWith(join('site', 'index.html')))).toBe(true);
    expect(files.some((f) => f.endsWith(join('dash', 'index.html')))).toBe(true);
  });

  it('finds a banned character when one is there', () => {
    const sample = `a ${BANNED[0]![0]} b`;
    expect(BANNED.some(([ch]) => sample.includes(ch))).toBe(true);
  });

  it('has no em dashes, en dashes or curly quotes', () => {
    const found: string[] = [];
    for (const file of files) {
      const lines = readFileSync(file, 'utf8').split('\n');
      lines.forEach((line, i) => {
        for (const [ch, name] of BANNED) {
          if (line.includes(ch)) found.push(`${relative(WEB, file)}:${i + 1} ${name}`);
        }
      });
    }
    expect(found).toEqual([]);
  });
});

describe('honesty lines', () => {
  const footer = readFileSync(join(WEB, 'site', 'partials', 'footer.html'), 'utf8');
  const pages = ['index.html', 'judge/index.html', 'evidence/index.html', 'how/index.html', 'app/index.html'];

  it('the site footer carries both lines', () => {
    expect(footer).toContain('Prototype, not for real-world use.');
    expect(footer).toContain('Advisory, not a safety system.');
  });

  it('every site page includes the footer', () => {
    for (const page of pages) {
      expect(readFileSync(join(WEB, 'site', page), 'utf8'), page).toMatch(/<!--\s*include:footer\b/);
    }
  });

  it('the dash carries both lines in full, on screen', () => {
    const dash = readFileSync(join(WEB, 'dash', 'index.html'), 'utf8');
    const bar = /<p class="bar__note">([^<]*)<\/p>/.exec(dash)?.[1] ?? '';
    expect(bar).toBe('Prototype, not for real-world use. Advisory only.');
  });
});

it('explains what the operator supplies before browser settings work', () => {
  const guide = readFileSync(join(WEB, 'README.md'), 'utf8');
  const dash = readFileSync(join(WEB, 'dash', 'index.html'), 'utf8');
  const app = readFileSync(join(WEB, 'site', 'app', 'index.html'), 'utf8');
  expect.soft(guide).toContain('python3 -I tests/target/run.py push');
  expect.soft(guide).toContain('/tmp/po-secret/pair-code');
  expect.soft(guide).toContain('PO_BRIDGE_ORIGINS=http://localhost:5174');
  expect.soft(CODE_NEEDED).toContain('operator');
  expect.soft(dash).toContain(`id="pair-code-hint">${CODE_NEEDED}.</p>`);
  expect.soft(app).toMatch(/operator.*code.*Setup/);
});

describe('the hero says what the tests were', () => {
  const home = readFileSync(join(WEB, 'site', 'index.html'), 'utf8');
  const TAGLINE =
    'Pull Over turns a siren into light on the dash and a buzz on the phone, for Deaf and hard-of-hearing drivers. On my QNX 8.0 bench, the warning held when the stereo crashed.';
  const BENCH = 'Recorded bench tests on a QNX 8.0 guest in QEMU, not a car.';

  it('keeps the phone buzz and the stereo crash in separate sentences: the counted crash runs had no phone in them', () => {
    for (const sentence of home.split(/\.\s/)) {
      if (/buzz/i.test(sentence)) expect(sentence).not.toMatch(/stereo/i);
    }
  });

  it('carries the tagline, with the bench line right under it', () => {
    expect(home).toContain(`<p class="hero__pitch">${TAGLINE}</p>\n          <p class="hero__bench">${BENCH}</p>`);
  });

  it('says both in the page description too', () => {
    expect(home).toMatch(new RegExp(`<meta name="description" content="${TAGLINE.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} ${BENCH.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`));
  });
});

describe('the pictures are live screens or real stills from bench tests, not promises', () => {
  const home = readFileSync(join(WEB, 'site', 'index.html'), 'utf8');
  const app = readFileSync(join(WEB, 'site', 'app', 'index.html'), 'utf8');
  const art = join(WEB, 'site', 'public', 'art');

  it('the hero mounts the live dash and the tall layout, says what they are, and keeps the PO-T1 still for a browser without scripts', () => {
    expect(home).toContain('id="hero-dash"');
    expect(home).toContain('id="hero-phone"');
    expect(home).toContain(
      '<figcaption>One step of a recorded QNX run, drawn by the dash code in your browser: the car screen, and the tall layout the phone apps follow. The arrow points to the side the driver set, not to the siren. Prototype, not for real-world use.</figcaption>',
    );
    expect(home).toMatch(/<noscript><img src="\/art\/dash-siren-bench\.webp"[^>]*><\/noscript>/);
    expect(statSync(join(art, 'dash-siren-bench.webp')).size).toBeGreaterThan(1000);
  });

  it('the phone sections show the Pixel still from the Android record, with its caption', () => {
    for (const page of [home, app]) {
      expect(page).toContain('src="/art/phone-siren-bench.webp"');
      expect(page).toContain('<figcaption>The Android app on a Pixel 10 during a recorded-siren bench test, reading the QNX stream over USB.</figcaption>');
    }
    expect(statSync(join(art, 'phone-siren-bench.webp')).size).toBeGreaterThan(1000);
  });

  it('no placeholder picture is left to promise a final one', () => {
    expect(readdirSync(art).filter((f) => /placeholder/i.test(f))).toEqual([]);
    for (const page of [home, app]) expect(page).not.toMatch(/placeholder picture|final picture/i);
  });
});

describe('what the site says about phones matches the phone record', () => {
  const pages = ['index.html', 'app/index.html', 'how/index.html'].map((p) => readFileSync(join(WEB, 'site', p), 'utf8'));
  const how = pages[2]!;

  it('no page says no phone has met QNX: an Android phone has (evidence/android)', () => {
    for (const page of pages) expect(page).not.toMatch(/not yet tested with the QNX car/i);
  });

  // /how/ keeps two short lines per step: it names the phones that showed the warning and
  // links each record. /app/ carries the full phone sentences checked below, and home keeps one.
  it('/how/ says which phones showed the warning on recorded sirens, and links each record', () => {
    expect(how).toContain('A Pixel 10 and a real iPhone 17 Pro showed the warning too, on recorded sirens.');
    for (const rec of ['android/README', 'android/pixel-release/README', 'ios/physical-iphone/README']) {
      expect(how).toMatch(new RegExp(`github\\.com/StephenSook/pull-over/blob/[0-9a-f]{40}/evidence/${rec}\\.md`));
    }
  });

  it('home and /app/ say a buzz at each SIREN, and cite the film phone record', () => {
    expect(pages[0]).toContain('On the bench, a Pixel 10 showed the same warning and logged a buzz at each SIREN.');
    expect(pages[1]).toContain('logged a buzz at each SIREN, with none during CLEARING');
    for (const page of [pages[0]!, pages[1]!]) {
      expect(page).toMatch(/github\.com\/StephenSook\/pull-over\/blob\/[0-9a-f]{40}\/evidence\/film\/phone\/README\.md/);
    }
  });

  // evidence/android/pixel-release: the published APK on a locked Pixel 10, woken by the
  // app's full-screen alert while the QNX stream carried SIREN from a recorded siren (REPLAY).
  it('/app/ names the locked-phone alert as a recorded siren, and links the Pixel release record', () => {
    const app = pages[1]!;
    expect(app).toContain('a locked Pixel 10 woke and showed the full-screen siren alert');
    expect(app).toContain('when QNX raised SIREN on a recorded siren');
    expect(app).toMatch(/github\.com\/StephenSook\/pull-over\/blob\/[0-9a-f]{40}\/evidence\/android\/pixel-release\/README\.md/);
  });

  // evidence/ios/physical-iphone, "Limits of this run": haptics were not measured, a locked phone does not
  // keep the stream, and its Lock Screen showed SIREN after the stream had closed.
  it('/app/ says what was not shown on an iPhone: the vibration, and a locked phone that keeps up', () => {
    const record = readFileSync(join(WEB, '..', 'evidence', 'ios', 'physical-iphone', 'README.md'), 'utf8');
    expect(record).toContain('Haptics and the Dynamic Island were not measured.');
    expect(record).toContain('A locked phone does not keep the stream.');
    expect(record).toContain('A locked phone can show an old warning.');
    const limit = 'Vibration was logged on Android only. On iPhone, keep the app open. A locked iPhone stops updating and can keep showing an old warning.';
    expect(pages[1]!.split(limit).length - 1).toBe(1);
    expect(pages[1]).not.toMatch(/as the dash,? and vibrates/);
  });

  // evidence/ios/physical-iphone: a real iPhone 17 Pro read the QNX bridge over Wi-Fi and,
  // with the app open, showed the SIREN screen each time a recorded siren played in the guest.
  // The Simulator-only sentence stopped being true with that record.
  it('/app/ says a real iPhone showed SIREN with the app open, and no page says Simulator only', () => {
    expect(pages[1]).toContain('With the app open, a real iPhone 17 Pro showed the SIREN screen each time a recorded siren played in the QNX guest.');
    expect(pages[1]).toMatch(/github\.com\/StephenSook\/pull-over\/blob\/[0-9a-f]{40}\/evidence\/ios\/physical-iphone\/README\.md/);
    for (const page of pages) {
      expect(page).toContain('Pixel 10');
      expect(page).not.toContain('only in the iOS Simulator');
      expect(page).not.toContain('iPhone not yet tested with QNX');
    }
  });
});

describe('what the site says about killing the AI check matches the logs', () => {
  const how = readFileSync(join(WEB, 'site', 'how', 'index.html'), 'utf8');
  const qnx = readFileSync(join(WEB, 'site', 'src', 'content', 'qnx.json'), 'utf8');

  // The QNX pieces (qnx.json) are drawn on /how/ under the steps, with their logs.
  it('says the siren alone warned and a siren under music did not, in the QNX pieces', () => {
    expect(qnx).toContain('With the AI check killed, a recorded siren on its own still raised the warning.');
    expect(qnx).toContain('A recorded siren under music did not');
  });

  it('the /how/ steps never name the AI-check kill without the miss under music', () => {
    if (/AI check killed/i.test(how)) expect(how).toContain('A recorded siren under music did not');
  });
});

describe('the busy-CPU priority test on /how/', () => {
  const how = readFileSync(join(WEB, 'site', 'how', 'index.html'), 'utf8');
  const section = /<section[^>]*id="priorities"[\s\S]*?<\/section>/.exec(how)?.[0] ?? '';
  const target = (tag: string) => readFileSync(join(WEB, '..', 'evidence', 'target', `prio_busy-${tag}.log`), 'utf8');

  it('says fail and pass as the two logs do, and links both', () => {
    expect(target('red')).toContain('PRIO_BUSY verdict rc=1');
    expect(target('green')).toContain('PRIO_BUSY verdict rc=0');
    for (const row of ['mic                      1001  70f', 'listener                 1001  69f', 'pullover                 1002  68f']) expect(target('green')).toContain(row);
    expect(section).toContain('The warning path failed it at our old priorities and passed it at 70, 69 and 68.');
    for (const tag of ['red', 'green']) expect(section).toMatch(new RegExp(`/blob/[0-9a-f]{40}/evidence/target/prio_busy-${tag}\\.log`));
  });

  it('keeps the counted null beside it, and gives no block count, rate or time', () => {
    expect(section).toContain('In the counted comparison, under a lighter load, our priorities showed no advantage.');
    const words = section.replace(/<[^>]*>/g, ' ');
    expect(words).not.toMatch(/\b(4|181)\b|\bblocks?\b|\bseconds?\b|\bms\b|%/);
  });
});

describe('what the site says about live sound and the stereo cut keeps the wording checked by hand against the counted runs', () => {
  // These tests check the pages' words and link shapes only. The numbers were checked by hand
  // against these folders. evidence/prereg-2026-12-11*/live: a siren through the air raised SIREN, our song through the
  // air raised 24 false alarms in 5 runs on each detector. evidence/prereg-2026-12-11*/software:
  // with a song mixed into the clip itself, so music stayed in the mic after the cut, every gate-on
  // run was late (r1). The first runs' cut
  // (C4, 5 of 5 and 15 of 15) took the song away with the stereo.
  const read = (...p: string[]) => readFileSync(join(WEB, 'site', ...p), 'utf8');
  const how = read('how', 'index.html');
  const evidence = read('evidence', 'index.html');
  const home = read('index.html');
  const arch = JSON.parse(read('src', 'content', 'arch.json')) as { nodes: { id: string; text: string }[] };

  it('/how/ and its picture name the LIVE path with its music limit, and no longer say there is no live path', () => {
    expect(how).not.toContain('recorded clips played inside QNX, not a live mic');
    expect(how).toContain('labelled LIVE');
    expect(how).toContain('Over the air, our song still raises false alarms.');
    // The counts and the caveat on them live on /evidence/.
    expect(evidence).toContain('These runs cannot tell us which change helped.');
    const sound = arch.nodes.find((n) => n.id === 'clips');
    expect(sound?.text).toContain('(LIVE)');
    expect(sound?.text).toContain('false-alarms');
    expect(sound?.text).not.toMatch(/not a live mic/i);
  });

  it('/how/ says the song was gone in the stereo-kill runs, and late when it stayed', () => {
    expect(how).toContain('After a test killed the stereo, the warning came back, and the song stopped with it.');
    expect(how).toContain('the warning came late, outside the test window, in every counted run with the stereo gate on');
  });

  it('the evidence page says the first stereo cut was a siren alone, gives the live limit, and pins its links', () => {
    expect(evidence).toContain('was a siren alone, because the song stopped with the stereo');
    expect(evidence).toContain('<strong>FAIL.</strong>');
    expect(evidence).toContain('We have not built a detector that can tell these alarms from sirens.');
    for (const f of ['prereg-2026-12-11/live', 'prereg-2026-12-11-ml/live', 'prereg-2026-12-11/software', 'prereg-2026-12-11-ml/software', 'prereg-2026-12-11-ml/mixed', 'prereg-2026-12-11-ml2/live', 'prereg-2026-12-11-ml2/software', 'prereg-2026-12-11-ml2/heldout']) {
      expect(evidence).toMatch(new RegExp(`/blob/[0-9a-f]{40}/evidence/${f}/README\\.md`));
    }
  });

  it('the first 25 runs are labelled as the earlier detector wherever they lead, with the way to the current build', () => {
    const manifest = JSON.parse(read('public', 'evidence', 'manifest.json')) as { counted: { id: string; title: string; lede: string }[] };
    const first = manifest.counted.find((s) => s.id === 'prereg');
    expect(first?.title).toContain('earlier detector');
    expect(first?.lede).toContain("The current build's runs are under Later tests.");
    for (const page of [evidence, read('judge', 'index.html')]) expect(page).toContain('The first table is the earlier detector.');
    expect(evidence).toContain('Build 3 is the current build.');
  });

  it('home says the song stopped with the stereo', () => {
    expect(home).toContain('The song stopped with the stereo.');
  });
});

describe('never-say phrases on public copy', () => {
  // From the project's never-say list: timing and load claims, live-sound
  // claims, phone claims before a phone has met the QNX car, "first" claims,
  // and outcome claims about real crashes.
  const BANNED: [RegExp, string][] = [
    [/real-time guarantee|hard real-time|deterministic|stays on time|on time under load|lower latency|faster than/i, 'timing or load claim'],
    [/(?<!not a )live mic|live microphone|real ambulance|heard a real|on the road today|tested in a (car|vehicle)/i, 'live sound claim'],
    [/phone buzzes|phone vibrates when|works on your phone/i, 'phone claim'],
    [/\b(the )?first (to|car|system|app|product|of its kind)\b|\bthe only (one|system|app|product|way)\b|no one else/i, '"first" claim'],
    [/would have (saved|prevented)|could have prevented|prevents? (a |the )?crash/i, 'outcome claim'],
    [/our own (songs|music)/i, 'songs must be called generated'],
    [/\bAI (detects|decides)|AI-powered/i, 'AI claim'],
    // Claims the claims audit retired. Each one overstated a bench result.
    [/see the siren coming|pull over in time|music loud|loud music|siren still gets through|goes out with it|\bIgnored\b/i, 'filter or outcome overstated'],
    [/never blank|warnings still work|raw mic|emergency vehicle near|no siren heard/i, 'warning screen overstated'],
    [/same screen the car shows|live from the car|put the phone in the mount|on the same network can/i, 'vehicle or network setup claim'],
    [/counts? each (published )?number again|nothing on it is typed|loads the (committed )?run logs/i, 'evidence page overstated'],
    [/being fixed|two recorded siren clips|\bthe stereo crashes\b/i, 'stale or wrong run detail'],
    [/vibration for each recorded siren/i, 'phone record overstated: one buzz per SIREN span, none in CLEARING'],
    [/still raised the warning after the AI check was killed/i, 'AI-kill result overstated: only the siren alone warned; under music it did not'],
    [/\b(?:SLM|QNX|stereo|restart\w*)\b[^.]{0,80}\b(?:at once|immediately|instantly|quickly)\b|\b(?:at once|immediately|instantly|quickly)\b[^.]{0,80}\b(?:SLM|QNX|stereo|restart\w*)\b/i, 'speed word next to SLM, QNX, the stereo or a restart (licence 4.6(i); no timing claims)'],
    [/time in (NO SOUND|NOT SURE|LISTENING|SIREN|CLEARING|HELD)/i, 'timing shown from a recording'],
    [/final picture/i, 'a promise of a picture that does not exist; show a real still'],
  ];
  const surfaces = [
    ...['index.html', 'judge/index.html', 'evidence/index.html', 'how/index.html', 'app/index.html'].map((p) => join(WEB, 'site', p)),
    ...readdirSync(join(WEB, 'site', 'partials')).map((p) => join(WEB, 'site', 'partials', p)),
    join(WEB, 'dash', 'index.html'),
    join(WEB, 'site', 'src', 'content', 'qnx.json'),
    join(WEB, 'site', 'src', 'content', 'app.json'),
    // The /how/ picture's words.
    join(WEB, 'site', 'src', 'content', 'arch.json'),
    join(WEB, 'site', 'public', 'evidence', 'replays', 'index.json'),
    // Code that puts words on the warning screen, the drive and the evidence page.
    join(WEB, 'shared', 'view.ts'),
    join(WEB, 'site', 'src', 'pages', 'home.ts'),
    join(WEB, 'site', 'src', 'pages', 'evidence.ts'),
    join(WEB, 'dash', 'src', 'main.ts'),
    ...readdirSync(join(WEB, 'site', 'replay-src')).map((p) => join(WEB, 'site', 'replay-src', p)),
    ...readdirSync(join(WEB, 'site', 'public', 'evidence', 'replays'))
      .filter((p) => p.endsWith('.steps.json'))
      .map((p) => join(WEB, 'site', 'public', 'evidence', 'replays', p)),
  ];

  it('finds a banned phrase when one is there', () => {
    expect(BANNED.some(([re]) => re.test('The phone buzzes when QNX hears it.'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('The first system to warn Deaf drivers.'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('Recorded sound, not a live mic'))).toBe(false);
    expect(BANNED.some(([re]) => re.test('The first four objects say LIVE.'))).toBe(false);
    expect(BANNED.some(([re]) => re.test('A Deaf driver feels and sees the siren coming, even with the music loud.'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('AI check offline, warnings still work'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('Put the phone in the mount.'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('Time in SIREN'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('SLM restarted the listener immediately.'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('Instantly, the stereo is gone.'))).toBe(true);
    expect(BANNED.some(([re]) => re.test('SLM started it again and the state read RESTARTING while it came back.'))).toBe(false);
    // The tagline itself is allowed.
    expect(BANNED.some(([re]) => re.test('a buzz on the phone, for Deaf and hard-of-hearing drivers. On my QNX 8.0 bench, the warning held when the stereo crashed.'))).toBe(false);
  });

  it('none is on any page, partial, dash or content file', () => {
    expect(surfaces.length).toBeGreaterThanOrEqual(18);
    const found: string[] = [];
    for (const file of surfaces) {
      const text = readFileSync(file, 'utf8');
      for (const [re, why] of BANNED) {
        const m = re.exec(text);
        if (m) found.push(`${relative(WEB, file)}: "${m[0]}" (${why})`);
      }
    }
    expect(found).toEqual([]);
  });

  it('matches each shipped recording name to its placeholder flag', () => {
    const index = JSON.parse(readFileSync(join(WEB, 'site', 'public', 'evidence', 'replays', 'index.json'), 'utf8')) as {
      replays: { file: string; placeholder: boolean }[];
    };
    for (const r of index.replays) {
      expect(r.placeholder, r.file).toBe(/placeholder/i.test(r.file));
    }
    expect(index.replays.length).toBeGreaterThan(0);
  });

  it('the home page says in its own HTML what the first replay is, before any script runs', () => {
    const index = JSON.parse(readFileSync(join(WEB, 'site', 'public', 'evidence', 'replays', 'index.json'), 'utf8')) as {
      replays: { file: string; placeholder: boolean; origin?: string }[];
    };
    const home = readFileSync(join(WEB, 'site', 'index.html'), 'utf8');
    const first = index.replays[0]!;
    const placeholder = first.placeholder || /placeholder/i.test(first.file);
    expect(home).toContain('<li class="chip">REPLAY</li>');
    if (placeholder) {
      expect(home).toContain('PLACEHOLDER, not a QNX run');
    } else {
      expect(home).not.toContain('PLACEHOLDER, not a QNX run');
      expect(home).toContain(`id="drive-origin">${first.origin}</li>`);
    }
  });

  it('no evidence log is listed without a committed file', () => {
    const manifest = JSON.parse(readFileSync(join(WEB, 'site', 'public', 'evidence', 'manifest.json'), 'utf8')) as {
      logs: { file: string }[];
    };
    for (const log of manifest.logs) {
      expect(statSync(join(WEB, 'site', 'public', 'evidence', log.file)).isFile(), log.file).toBe(true);
    }
  });
});
