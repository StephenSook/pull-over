/**
 * Draws a DashView into the DOM. Used by the dash itself and by the replay
 * on the site, so the site shows the real screen, not a drawing of it.
 */
import './dash-view.css';
import { ALERT_PULSE_MS, announcementOf, type DashView, type Fact, type Shape } from './view';

const S = (body: string): string =>
  `<svg viewBox="0 0 100 100" focusable="false" aria-hidden="true">${body}</svg>`;

const ARROW = 'M4 38h50V12l42 38-42 38V62H4z';

const SHAPES: Record<Shape, string> = {
  ring: S('<circle cx="50" cy="50" r="38" fill="none" stroke="currentColor" stroke-width="12"/><circle cx="50" cy="50" r="9" fill="currentColor"/>'),
  'arrow-right': S(`<path d="${ARROW}" fill="currentColor"/>`),
  'arrow-left': S(`<path d="${ARROW}" fill="currentColor" transform="translate(100 0) scale(-1 1)"/>`),
  fade: S('<circle cx="50" cy="50" r="38" fill="none" stroke="currentColor" stroke-width="12" stroke-dasharray="20 14"/>'),
  diamond: S('<path d="M50 4l46 46-46 46L4 50z" fill="none" stroke="currentColor" stroke-width="10" stroke-linejoin="round"/><path d="M50 30v24" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><circle cx="50" cy="69" r="6" fill="currentColor"/>'),
  mute: S('<rect x="36" y="10" width="28" height="46" rx="14" fill="currentColor"/><path d="M22 46a28 28 0 0 0 56 0M50 74v16" fill="none" stroke="currentColor" stroke-width="9" stroke-linecap="round"/><path d="M12 12l76 76" stroke="currentColor" stroke-width="11" stroke-linecap="round"/>'),
  hold: S('<rect x="6" y="6" width="88" height="88" rx="12" fill="none" stroke="currentColor" stroke-width="10"/><rect x="30" y="28" width="14" height="44" fill="currentColor"/><rect x="56" y="28" width="14" height="44" fill="currentColor"/>'),
  restart: S('<path d="M82 50a32 32 0 1 1-10-23" fill="none" stroke="currentColor" stroke-width="11" stroke-linecap="round"/><path d="M60 6l30 6-12 28z" fill="currentColor"/>'),
  down: S('<rect x="6" y="6" width="88" height="88" rx="12" fill="none" stroke="currentColor" stroke-width="10"/><path d="M30 30l40 40M70 30L30 70" stroke="currentColor" stroke-width="11" stroke-linecap="round"/>'),
  unlink: S('<path d="M6 50h28M66 50h28" stroke="currentColor" stroke-width="14" stroke-linecap="round"/><path d="M58 22L42 78" stroke="currentColor" stroke-width="9" stroke-linecap="round"/>'),
  error: S('<path d="M50 8l44 80H6z" fill="none" stroke="currentColor" stroke-width="10" stroke-linejoin="round"/><path d="M50 38v24" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><circle cx="50" cy="75" r="6" fill="currentColor"/>'),
  dots: S('<circle cx="18" cy="50" r="10" fill="currentColor"/><circle cx="50" cy="50" r="10" fill="currentColor"/><circle cx="82" cy="50" r="10" fill="currentColor"/>'),
};

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, parent: HTMLElement): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.className = cls;
  parent.appendChild(node);
  return node;
}

function setText(node: HTMLElement, text: string | null): void {
  const next = text ?? '';
  if (node.textContent !== next) node.textContent = next;
  node.hidden = next === '';
}

function fillFacts(dl: HTMLElement, facts: readonly Fact[]): void {
  const want = facts.map((f) => `${f.k}\u0000${f.v}`).join('\u0001');
  if (dl.dataset.sig === want) return;
  dl.dataset.sig = want;
  dl.replaceChildren();
  for (const f of facts) {
    const row = el('div', 'po-dash__fact', dl);
    el('dt', '', row).textContent = f.k;
    el('dd', '', row).textContent = f.v;
  }
  dl.hidden = facts.length === 0;
}

function fillList(ul: HTMLElement, items: readonly string[], cls: string): void {
  const want = items.join('\u0001');
  if (ul.dataset.sig === want) return;
  ul.dataset.sig = want;
  ul.replaceChildren();
  for (const text of items) el('li', cls, ul).textContent = text;
  ul.hidden = items.length === 0;
}

export interface DashHandle {
  root: HTMLElement;
  update(view: DashView): void;
}

export interface MountOptions {
  /** Announce changes to screen readers. Off for a second copy on the same page. */
  announce?: boolean;
}

export function mountDash(root: HTMLElement, opts: MountOptions = {}): DashHandle {
  root.classList.add('po-dash');
  root.style.setProperty('--po-pulse', `${ALERT_PULSE_MS}ms`);
  root.replaceChildren();

  const labels = el('ul', 'po-dash__labels', root);
  const main = el('div', 'po-dash__main', root);
  const shape = el('div', 'po-dash__shape', main);
  shape.setAttribute('aria-hidden', 'true');
  const text = el('div', 'po-dash__text', main);
  const word = el('p', 'po-dash__word', text);
  const action = el('p', 'po-dash__action', text);
  const line = el('p', 'po-dash__line', text);
  const recall = el('p', 'po-dash__recall', text);
  const notices = el('ul', 'po-dash__notices', root);
  const facts = el('dl', 'po-dash__facts', root);
  const live = el('p', 'po-dash__live', root);
  if (opts.announce !== false) {
    live.setAttribute('role', 'status');
    live.setAttribute('aria-live', 'assertive');
  } else {
    live.hidden = true;
  }

  let lastKey = '';
  let lastShape = '';

  return {
    root,
    update(view: DashView): void {
      root.dataset.tone = view.tone;
      root.dataset.alert = view.alert ? 'true' : 'false';
      root.dataset.screen = view.key;
      if (lastShape !== view.shape) {
        shape.innerHTML = SHAPES[view.shape];
        root.dataset.shape = view.shape;
        lastShape = view.shape;
      }
      setText(word, view.word);
      setText(action, view.action);
      setText(line, view.line);
      setText(recall, view.recall);
      fillList(labels, view.labels, 'po-dash__label');
      fillList(notices, view.notices, 'po-dash__notice');
      fillFacts(facts, view.facts);
      // Announce when the meaning changes: a new screen or a new notice.
      const key = [view.key, ...view.notices].join('|');
      if (lastKey !== key && opts.announce !== false) {
        live.textContent = announcementOf(view);
      }
      lastKey = key;
    },
  };
}
