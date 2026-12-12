// A stand-in for the QNX bridge, for building and checking the dash only.
// It is NOT QNX and nothing it sends is evidence. Every object says so in
// its `qnx` field, and `source` is REPLAY unless a scenario asks otherwise.
//
//   npm run mock            (port 8090)
//   PORT=8091 npm run mock
//
// The first path segment picks the scenario, so the dash can be pointed at
//   http://localhost:8090/siren-right   ->  GET /siren-right/state
import http from 'node:http';

const PORT = Number(process.env.PORT ?? 8090);
const HEARTBEAT_MS = 400;

const base = {
  v: 1,
  boot_id: 'mock0001',
  state: 'LISTENING',
  since_ms: 0,
  age_ms: 64,
  pattern: 'none',
  trend: 'unknown',
  ref: 'OK',
  ai: 'ON',
  side: 'right',
  source: 'REPLAY',
  procs: { mic: 101, listener: 102, pullover: 103, classifier: 104, tunes: 105 },
  qnx: 'MOCK BRIDGE, not QNX',
};

/** Each scenario is a list of steps: [delay in ms, object fields | 'silence' | 'garbage']. */
const SCENARIOS = {
  listening: [[0, {}]],
  live: [[0, { source: 'LIVE' }]],
  mixed: [[0, { source: 'MIXED' }]],
  'no-input': [[0, { source: 'NONE' }]],
  'siren-right': [[0, { state: 'SIREN', pattern: 'wail', side: 'right' }]],
  'siren-left': [[0, { state: 'SIREN', pattern: 'yelp', trend: 'closer', side: 'left' }]],
  'siren-passing': [[0, { state: 'SIREN', pattern: 'wail', trend: 'passing', side: 'right' }]],
  'siren-faults': [[0, { state: 'SIREN', pattern: 'hilo', ref: 'LOST', ai: 'OFFLINE' }]],
  clearing: [[0, { state: 'CLEARING' }]],
  inconclusive: [[0, { state: 'INCONCLUSIVE' }]],
  'no-sound': [[0, { state: 'NO_SOUND', age_ms: 5200 }]],
  held: [[0, { state: 'HELD', age_ms: 8400 }]],
  restarting: [[0, { state: 'SIREN', pattern: 'wail' }], [600, { state: 'RESTARTING' }]],
  'state-down': [[0, { state: 'LISTENING' }], [600, { state: 'STATE_DOWN' }]],
  'ai-offline': [[0, { ai: 'OFFLINE' }]],
  lost: [[0, {}], [300, 'silence']],
  'lost-siren': [[0, { state: 'SIREN', pattern: 'wail' }], [300, 'silence']],
  error: [[0, {}], [300, 'garbage']],
  drive: [
    [0, {}],
    [3000, { state: 'SIREN', pattern: 'wail' }],
    [4000, { state: 'SIREN', pattern: 'wail', ai: 'OFFLINE' }],
    [3000, { state: 'CLEARING', ai: 'OFFLINE' }],
    [3000, {}],
  ],
};

const cors = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization',
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  'Cache-Control': 'no-store',
};

let seq = 0;
const started = Date.now();

function objectFor(fields) {
  seq += 1;
  return JSON.stringify({ ...base, ...fields, seq });
}

function stream(res, steps, loop) {
  res.writeHead(200, { ...cors, 'Content-Type': 'text/event-stream', Connection: 'keep-alive' });
  let silent = false;
  let garbage = false;
  let closed = false;
  const hb = setInterval(() => {
    if (silent) return;
    if (garbage) res.write('event: state\ndata: {"v":1,"seq":\n\n');
    else res.write(': hb\n\n');
  }, HEARTBEAT_MS);
  res.on('close', () => {
    closed = true;
    clearInterval(hb);
  });
  let i = 0;
  const next = () => {
    if (closed) return;
    const step = steps[i];
    if (!step) {
      if (!loop) return;
      i = 0;
      next();
      return;
    }
    setTimeout(() => {
      if (closed) return;
      const what = step[1];
      if (what === 'silence') silent = true;
      else if (what === 'garbage') garbage = true;
      else res.write(`event: state\ndata: ${objectFor(what)}\n\n`);
      i += 1;
      next();
    }, step[0]);
  };
  next();
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url ?? '/', 'http://x');
  const parts = url.pathname.split('/').filter(Boolean);
  const name = parts.length > 1 ? parts[0] : 'drive';
  const leaf = parts[parts.length - 1] ?? '';
  const steps = SCENARIOS[name];

  if (req.method === 'OPTIONS') {
    res.writeHead(204, cors).end();
    return;
  }
  if (!steps) {
    res.writeHead(404, cors).end(`unknown scenario. Try: ${Object.keys(SCENARIOS).join(', ')}\n`);
    return;
  }
  if (leaf === 'state') {
    stream(res, steps, name === 'drive');
    return;
  }
  if (leaf === 'state.json') {
    const last = steps.at(-1)[1];
    if (last === 'garbage') {
      res.writeHead(200, { ...cors, 'Content-Type': 'application/json' }).end('{"v":1,"seq":');
      return;
    }
    if (last === 'silence') {
      // A dead link answers nothing new: let the stream tell the story.
      res.writeHead(503, cors).end();
      return;
    }
    res.writeHead(200, { ...cors, 'Content-Type': 'application/json' }).end(objectFor(steps[0][1]));
    return;
  }
  if (leaf === 'health') {
    res
      .writeHead(200, { ...cors, 'Content-Type': 'application/json' })
      .end(JSON.stringify({ v: 1, boot_id: base.boot_id, uptime_ms: Date.now() - started }));
    return;
  }
  if (leaf === 'settings' && req.method === 'POST') {
    const refused = name.startsWith('siren');
    res
      .writeHead(202, { ...cors, 'Content-Type': 'application/json' })
      .end(JSON.stringify(refused ? { accepted: false, reason: 'a warning is active' } : { accepted: true, reason: 'mock' }));
    return;
  }
  res.writeHead(404, cors).end();
});

server.listen(PORT, () => {
  console.log(`mock bridge (not QNX) on http://localhost:${PORT}  scenarios: ${Object.keys(SCENARIOS).join(', ')}`);
});
