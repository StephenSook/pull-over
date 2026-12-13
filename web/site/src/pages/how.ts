import { byId, h } from '../../../shared/dom';
import arch from '../content/arch.json';
import content from '../content/qnx.json';
import { legendFor, pieceStatus, STATUS_MEANING, type PieceStatus } from '../legend';
import { repoBlob, repoCommit } from '../links';

const SVG = 'http://www.w3.org/2000/svg';

type WireKind = 'pulse' | 'devctl' | 'net' | 'shm' | 'copy';

const WIRE_WORD: Record<WireKind, string> = {
  pulse: 'QNX pulse or message',
  devctl: 'devctl to a resource manager',
  net: 'network (io-sock)',
  shm: 'shared memory',
  copy: 'file copy',
};

/** Where each box sits on the 1200 by 660 canvas: x, y, width, height. Layout only; the words come from arch.json. */
const CANVAS = { w: 1200, h: 660 };
const ZONE_BOX: Record<string, [number, number, number, number]> = {
  mac: [24, 40, 176, 556],
  qnx: [214, 40, 744, 600],
  screens: [974, 40, 202, 556],
};
const NODE_BOX: Record<string, [number, number, number, number]> = {
  clips: [38, 190, 148, 158],
  slm: [234, 70, 704, 84],
  pogate: [234, 190, 166, 104],
  classifier: [426, 190, 166, 104],
  mic: [234, 336, 166, 110],
  listener: [426, 336, 166, 110],
  pullover: [618, 336, 146, 110],
  bridge: [790, 336, 150, 110],
  pullctl: [234, 490, 166, 104],
  shm: [426, 490, 338, 104],
  tunes: [790, 490, 150, 104],
  dash: [988, 190, 174, 116],
  android: [988, 336, 174, 116],
  iphone: [988, 482, 174, 104],
};
/** The line of each wire on the canvas, and whether it ends in an arrow. */
const WIRE_PATH: Record<string, { d: string; arrow: boolean }> = {
  'clips>pogate': { d: 'M186 242H228', arrow: true },
  'pogate>mic': { d: 'M317 294V330', arrow: true },
  'clips>pullctl': { d: 'M112 348V542H228', arrow: true },
  'pullctl>mic': { d: 'M317 490V452', arrow: true },
  'mic>listener': { d: 'M400 390H420', arrow: true },
  'classifier>listener': { d: 'M509 294V330', arrow: true },
  'listener>pullover': { d: 'M592 390H612', arrow: true },
  'bridge>pullover': { d: 'M790 390H770', arrow: true },
  'bridge>dash': { d: 'M940 372H964V248H982', arrow: true },
  'bridge>android': { d: 'M940 408H982', arrow: true },
  // Down the gap between the bridge and the Android box, into the iPhone box.
  'bridge>iphone': { d: 'M940 432H964V534H982', arrow: true },
  'mic>shm': { d: 'M372 446V468H452V490', arrow: false },
  'listener>shm': { d: 'M509 446V490', arrow: false },
  // Down the gap between the listener and pullover.
  'classifier>shm': { d: 'M592 262H605V490', arrow: false },
  'tunes>shm': { d: 'M790 542H764', arrow: false },
};

function pct(n: number, of: number): string {
  return `${((n / of) * 100).toFixed(3)}%`;
}

function svgEl(tag: string, attrs: Record<string, string>): SVGElement {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

function wireSample(kind: WireKind): SVGElement {
  const svg = svgEl('svg', { viewBox: '0 0 46 12', class: `wire wire--${kind}`, 'aria-hidden': 'true', focusable: 'false' });
  svg.append(svgEl('path', { d: 'M2 6H38' }));
  if (kind !== 'shm') svg.append(svgEl('path', { d: 'M34 1l10 5-10 5z', class: 'wire__head' }));
  return svg;
}

/** The picture: boxes in zones, wires between them, and the same thing as a list for small screens and screen readers. */
function drawArch(): void {
  const root = byId('arch');
  const nameOf = new Map(arch.nodes.map((n) => [n.id, n.name]));

  const legend = h('ul', 'arch__legend');
  for (const kind of ['pulse', 'devctl', 'net', 'shm', 'copy'] as const) {
    const li = h('li', '');
    li.append(wireSample(kind), WIRE_WORD[kind]);
    legend.append(li);
  }

  const figure = h('div', 'arch');
  for (const zone of arch.zones) {
    const zb = ZONE_BOX[zone.id];
    if (!zb) continue;
    const z = h('section', `arch__zone arch__zone--${zone.id}`);
    z.style.setProperty('--x', pct(zb[0], CANVAS.w));
    z.style.setProperty('--y', pct(zb[1], CANVAS.h));
    z.style.setProperty('--w', pct(zb[2], CANVAS.w));
    z.style.setProperty('--h', pct(zb[3], CANVAS.h));
    z.append(h('h3', 'arch__zl', zone.label));
    for (const node of arch.nodes.filter((n) => n.zone === zone.id)) {
      const nb = NODE_BOX[node.id];
      if (!nb) continue;
      const el = h('div', `arch__node arch__node--${node.id}${node.warn ? ' arch__node--warn' : ''}${node.dashed ? ' arch__node--dashed' : ''}`);
      // Placed inside its zone, so the same markup stacks on a small screen.
      el.style.setProperty('--x', pct(nb[0] - zb[0], zb[2]));
      el.style.setProperty('--y', pct(nb[1] - zb[1], zb[3]));
      el.style.setProperty('--w', pct(nb[2], zb[2]));
      el.style.setProperty('--h', pct(nb[3], zb[3]));
      const top = h('p', 'arch__top');
      top.append(h('span', 'arch__name', node.name));
      if (node.prio !== undefined) {
        const p = h('span', 'arch__prio', String(node.prio));
        p.title = 'Priority';
        p.setAttribute('aria-label', `priority ${node.prio}`);
        top.append(p);
      }
      el.append(top, h('p', 'arch__text', node.text));
      if (node.warn) el.append(h('p', 'arch__flag', 'Warning path'));
      z.append(el);
    }
    figure.append(z);
  }

  const wires = svgEl('svg', { viewBox: `0 0 ${CANVAS.w} ${CANVAS.h}`, class: 'arch__wires', 'aria-hidden': 'true', focusable: 'false' });
  for (const w of arch.wires) {
    const line = WIRE_PATH[`${w.from}>${w.to}`];
    if (!line) continue;
    const g = svgEl('g', { class: `wire wire--${w.kind}` });
    g.append(svgEl('path', { d: line.d }));
    if (line.arrow) {
      // An arrow head at the end of the path, turned the way the last stroke runs.
      const pts: [number, number][] = [];
      let x = 0;
      let y = 0;
      for (const seg of line.d.matchAll(/([MHV])(-?\d+(?:\.\d+)?)(?:\s+(-?\d+(?:\.\d+)?))?/g)) {
        if (seg[1] === 'M') {
          x = Number(seg[2]);
          y = Number(seg[3]);
        } else if (seg[1] === 'H') x = Number(seg[2]);
        else y = Number(seg[2]);
        pts.push([x, y]);
      }
      const end = pts[pts.length - 1];
      const prev = pts[pts.length - 2];
      if (end && prev) {
        const angle = (Math.atan2(end[1] - prev[1], end[0] - prev[0]) * 180) / Math.PI;
        g.append(svgEl('path', { d: 'M0 -6l11 6-11 6z', class: 'wire__head', transform: `translate(${end[0]} ${end[1]}) rotate(${angle})` }));
      }
    }
    wires.append(g);
  }
  figure.append(wires);

  // The same wires in words: shown on small screens, read by screen readers everywhere.
  const talk = h('div', 'arch__talk');
  talk.append(h('h3', 'card__sub', 'How they talk'));
  const list = h('ul', 'arch__links');
  for (const w of arch.wires) {
    const li = h('li', '');
    li.append(wireSample(w.kind as WireKind), h('strong', '', `${nameOf.get(w.from) ?? w.from} to ${nameOf.get(w.to) ?? w.to}`), `: ${w.text} (${WIRE_WORD[w.kind as WireKind]}).`);
    list.append(li);
  }
  talk.append(list);

  root.replaceChildren(legend, figure, talk);
}

/** Priority bars, from the same boxes. The bar length is the priority number, nothing else. */
function drawPriorities(): void {
  const root = byId('prio');
  const ranked = arch.nodes.filter((n) => n.prio !== undefined).sort((a, b) => b.prio - a.prio);
  const top = ranked[0]?.prio ?? 1;
  const list = h('ol', 'bars');
  for (const n of ranked) {
    const li = h('li', `bar${n.warn ? ' bar--warn' : ''}`);
    const track = h('div', 'bar__track');
    const fill = h('div', 'bar__fill');
    fill.style.width = `${((n.prio / top) * 100).toFixed(2)}%`;
    track.append(fill);
    const fact = h('p', 'bar__fact');
    fact.append(h('span', 'bar__n', String(n.prio)), ` ${n.role}`);
    li.append(h('p', 'bar__name', n.name), track, fact);
    list.append(li);
  }
  const key = h('ul', 'bars__key');
  const a = h('li', '');
  a.append(h('span', 'bars__swatch bars__swatch--warn'), 'Warning path');
  const b = h('li', '');
  b.append(h('span', 'bars__swatch'), 'Everything else');
  key.append(a, b);
  const src = h('p', 'bars__src');
  const log = h('a', 'link', arch.priorityLog);
  log.href = repoBlob(arch.priorityCommit, arch.priorityLog) ?? '#';
  log.rel = 'noopener';
  src.append('Read back with pidin on the booted guest: ', log);
  root.replaceChildren(list, key, src);
}

/**
 * The QNX pieces, from content/qnx.json. A piece shows WIRED only when every
 * piece of its evidence links: the commit, and the log at the map's commit.
 * The legend above the list explains only the words the pieces show.
 */
function drawPieces(): void {
  const list = byId('qnx-list');
  const shown: PieceStatus[] = [];
  for (const piece of content.pieces) {
    const links = piece.evidence.map((e) => ({
      commit: repoCommit(e.commit),
      short: e.commit.slice(0, 7),
      log: repoBlob(content.map.commit, e.log),
      path: e.log,
    }));
    const status = pieceStatus(piece.status, links.length > 0 && links.every((l) => l.commit && l.log));
    const wired = status === 'WIRED';
    shown.push(status);
    const card = h('li', 'card card--piece');
    card.id = `qnx-${piece.id}`;
    const row = h('div', 'card__row');
    row.append(h('h3', 'card__h', piece.name), h('span', `status status--${status.toLowerCase()}`, status));
    card.append(row, h('p', '', piece.sentence));
    if (wired) {
      const ul = h('ul', 'proof');
      for (const l of links) {
        const li = h('li', '');
        const commit = h('a', 'link', `Commit ${l.short}`);
        commit.href = l.commit!;
        commit.rel = 'noopener';
        const log = h('a', 'link', l.path);
        log.href = l.log!;
        log.rel = 'noopener';
        li.append(commit, ', log ', log);
        ul.append(li);
      }
      // Closed, so the list reads as one sentence per piece. The proof is one click away.
      const fold = h('details', 'fold proof__fold');
      fold.append(h('summary', '', 'Log'), ul);
      card.append(fold);
    }
    list.append(card);
  }
  const legend = byId('qnx-legend');
  for (const status of legendFor(shown)) {
    const li = h('li', '');
    li.append(h('span', `status status--${status.toLowerCase()}`, status), ` ${STATUS_MEANING[status]}`);
    legend.append(li);
  }
  legend.hidden = legend.childElementCount === 0;
}

export function startHow(): void {
  drawArch();
  drawPriorities();
  drawPieces();
}
