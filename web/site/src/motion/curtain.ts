/**
 * The curtain: a signal-yellow sheet over six colour layers with bowl-shaped
 * bottom edges. It is the loader on a first visit and the cover between pages.
 * People who ask for reduced motion never see it: pages change at once.
 */
import gsap from 'gsap';

// The loader stays short: the page is clear about one second after the script runs.
const LIFT_S = 0.6;
const LIFT_STEP_S = 0.035;
const INNER_LIFT_S = 0.5;
const INNER_STEP_S = 0.03;
const COVER_S = 0.8;
const COVER_STEP_S = 0.055;
/** The share of the last layer's lift after which the page starts its own entrance. */
const REVEAL_AT = 0.35;
const INTRO_HOLD_S = 0.1;
const SAFETY_MS = 6000;
const GOLDEN = 0.618034;
const OFF = -112;

export interface Curtain {
  /** Covers the screen, then calls `then`. Calls it at once when motion is reduced. */
  cover(then: () => void): void;
}

function markSeen(): void {
  try {
    sessionStorage.setItem('po.seen', '1');
  } catch {
    // Private mode: the long intro plays again on the next page. No harm.
  }
}

export function startCurtain(reduced: boolean, onReveal: () => void): Curtain {
  const root = document.documentElement;
  const curtain = document.querySelector<HTMLElement>('.curtain');
  const mode = root.dataset.loading;

  if (reduced || !curtain) {
    root.removeAttribute('data-loading');
    onReveal();
    return {
      cover(then) {
        then();
      },
    };
  }

  const sheet = curtain.querySelector<HTMLElement>('.curtain__sheet');
  const layers = Array.from(curtain.querySelectorAll<HTMLElement>('.curtain__layer'));
  const bottomUp = sheet ? [...layers, sheet] : layers;
  const topDown = [...bottomUp].reverse();
  let busy = false;

  function rest(): void {
    root.removeAttribute('data-loading');
    curtain?.classList.remove('is-active');
    gsap.set(bottomUp, { clearProps: 'transform' });
    busy = false;
  }

  function lift(duration: number, step: number, delay: number): void {
    busy = true;
    const tl = gsap.timeline({ delay, onComplete: rest });
    let lastStart = 0;
    topDown.forEach((el, i) => {
      // A small uneven offset per layer, so the edges do not move as one block.
      lastStart = i * step + ((i * GOLDEN) % 1) * step * 0.5;
      tl.to(el, { yPercent: OFF, duration, ease: 'power3.inOut' }, lastStart);
    });
    tl.call(onReveal, [], lastStart + duration * REVEAL_AT);
  }

  if (mode === 'intro') {
    markSeen();
    const sticker = curtain.querySelector<HTMLElement>('.sticker');
    const sheen = curtain.querySelector<HTMLElement>('.sticker__sheen');
    if (sticker) {
      gsap.from(sticker, { scale: 0, rotate: -40, duration: 0.35, ease: 'back.out(1.9)' });
    }
    if (sheen) {
      gsap.fromTo(sheen, { xPercent: -130, opacity: 1 }, { xPercent: 130, duration: 0.45, delay: 0.1, ease: 'power2.inOut' });
    }
    lift(LIFT_S, LIFT_STEP_S, INTRO_HOLD_S);
  } else if (mode === 'inner') {
    markSeen();
    lift(INNER_LIFT_S, INNER_STEP_S, 0.05);
  } else {
    markSeen();
    onReveal();
  }

  // A page restored from the back-forward cache must not come back covered.
  window.addEventListener('pageshow', (e) => {
    if (e.persisted) {
      gsap.killTweensOf(bottomUp);
      rest();
    }
  });

  return {
    cover(then) {
      if (busy) {
        then();
        return;
      }
      busy = true;
      curtain.classList.add('is-active');
      gsap.set(bottomUp, { yPercent: OFF });
      const tl = gsap.timeline({ onComplete: then });
      bottomUp.forEach((el, i) => {
        tl.to(el, { yPercent: 0, duration: COVER_S, ease: 'power3.inOut' }, i * COVER_STEP_S);
      });
      // If the next page never arrives, give this one back.
      window.setTimeout(rest, SAFETY_MS);
    },
  };
}
