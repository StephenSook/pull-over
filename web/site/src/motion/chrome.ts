/**
 * Page chrome and motion: smooth scroll, the menu sheet, heading letters,
 * section entrances, the pinned three results and the scroll-driven band.
 * With reduced motion none of this moves: the page is the same content, still.
 */
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import Lenis from 'lenis';
import { startCurtain } from './curtain';

gsap.registerPlugin(ScrollTrigger);

export interface Chrome {
  reduced: boolean;
  /** Call after content that changes the page height has loaded. */
  refresh(): void;
}

function splitLetters(el: HTMLElement): HTMLElement[] {
  const text = el.textContent.trim();
  const sr = document.createElement('span');
  sr.className = 'vh';
  sr.textContent = text;
  const show = document.createElement('span');
  show.setAttribute('aria-hidden', 'true');
  const chars: HTMLElement[] = [];
  text.split(/\s+/).forEach((word, i, all) => {
    const w = document.createElement('span');
    w.className = 'word';
    for (const ch of word) {
      const c = document.createElement('span');
      c.className = 'char';
      c.textContent = ch;
      w.append(c);
      chars.push(c);
    }
    show.append(w);
    if (i < all.length - 1) show.append(' ');
  });
  el.replaceChildren(sr, show);
  return chars;
}

function startMenu(lenis: Lenis | null, reduced: boolean): void {
  const button = document.getElementById('menu-button');
  const menu = document.getElementById('menu');
  const close = document.getElementById('menu-close');
  const sheet = menu?.querySelector<HTMLElement>('.menu__sheet');
  if (!button || !menu || !close || !sheet) return;
  const outside = Array.from(document.querySelectorAll<HTMLElement>('main, .foot'));

  function focusables(): HTMLElement[] {
    return Array.from(menu?.querySelectorAll<HTMLElement>('a[href], button') ?? []);
  }

  function setOpen(open: boolean, returnFocus = true): void {
    button?.setAttribute('aria-expanded', String(open));
    for (const el of outside) el.inert = open;
    if (open) {
      if (menu) menu.hidden = false;
      lenis?.stop();
      if (!reduced && sheet) {
        gsap.fromTo(sheet, { yPercent: -105, rotate: 2 }, { yPercent: 0, rotate: 0, duration: 0.7, ease: 'back.out(1.9)' });
      }
      focusables()[0]?.focus();
    } else {
      if (menu) menu.hidden = true;
      lenis?.start();
      if (returnFocus) button?.focus();
    }
  }

  button.addEventListener('click', () => {
    setOpen(button.getAttribute('aria-expanded') !== 'true');
  });
  close.addEventListener('click', () => {
    setOpen(false);
  });
  menu.addEventListener('click', (e) => {
    if (e.target === menu) setOpen(false);
    else if (e.target instanceof Element && e.target.closest('a')) setOpen(false, false);
  });
  menu.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      setOpen(false);
      return;
    }
    if (e.key !== 'Tab') return;
    const items = focusables();
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) return;
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  });
}

/** Internal links: a jump on this page scrolls, another page gets the curtain. */
function startLinks(lenis: Lenis | null, cover: (then: () => void) => void): void {
  document.addEventListener('click', (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target instanceof Element ? e.target.closest<HTMLAnchorElement>('a[href]') : null;
    if (!a || a.target === '_blank' || a.hasAttribute('download') || a.hasAttribute('data-plain')) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin) return;
    const samePage = url.pathname === location.pathname && url.search === location.search;
    if (samePage) {
      if (url.hash === '') return;
      const target = document.getElementById(decodeURIComponent(url.hash.slice(1)));
      if (!target || !lenis) return;
      e.preventDefault();
      history.pushState(null, '', url.hash);
      lenis.scrollTo(target, { duration: 1.2 });
      if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: true });
      return;
    }
    e.preventDefault();
    cover(() => {
      location.assign(url.href);
    });
  });
}

function startPan(): void {
  const pin = document.querySelector<HTMLElement>('.moments__pin');
  const track = document.querySelector<HTMLElement>('.moments__track');
  if (!pin || !track) return;
  const root = document.documentElement;
  gsap.matchMedia().add('(min-width: 62rem)', () => {
    root.classList.add('pan-on');
    const distance = (): number => Math.max(0, track.scrollWidth - window.innerWidth);
    gsap.to(track, {
      x: () => -distance(),
      ease: 'none',
      scrollTrigger: {
        trigger: pin,
        pin: true,
        scrub: 0.6,
        start: 'top top',
        end: () => `+=${distance()}`,
        invalidateOnRefresh: true,
      },
    });
    return () => {
      root.classList.remove('pan-on');
      gsap.set(track, { clearProps: 'transform' });
    };
  });
}

function startBand(): void {
  const band = document.querySelector<HTMLElement>('.band');
  const row = document.getElementById('band-row');
  if (!band || !row) return;
  // Repeat the lines so the row is always wider than the screen.
  const unit = Array.from(row.children);
  for (let i = 0; i < 5; i++) for (const el of unit) row.append(el.cloneNode(true));
  gsap.to(row, {
    xPercent: -45,
    ease: 'none',
    scrollTrigger: { trigger: band, start: 'top bottom', end: 'bottom top', scrub: 0.6 },
  });
}

/**
 * Sections move in as they enter the window. Nothing is hidden ahead of time:
 * the content is on the page from the start, so a capture of the whole page,
 * a print, or a visitor who never scrolls still gets every section.
 */
function startEntrances(): void {
  const groups = document.querySelectorAll<HTMLElement>('main > .sheet:not(.hero):not(.pagehead):not(.moments) .wrap');
  for (const wrap of groups) {
    ScrollTrigger.create({
      trigger: wrap,
      start: 'top bottom',
      once: true,
      onEnter: () => {
        gsap.from(wrap.children, {
          y: 48,
          opacity: 0,
          duration: 0.8,
          ease: 'power3.out',
          stagger: 0.08,
          clearProps: 'transform,opacity',
        });
      },
    });
  }
  for (const n of document.querySelectorAll<HTMLElement>('.moment__n')) {
    ScrollTrigger.create({
      trigger: n,
      start: 'top bottom',
      once: true,
      onEnter: () => {
        gsap.from(n, { scale: 0, duration: 0.6, ease: 'back.out(1.9)', clearProps: 'transform' });
      },
    });
  }
}

export function startChrome(): Chrome {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let lenis: Lenis | null = null;

  if (!reduced) {
    lenis = new Lenis({ duration: 1.2, anchors: false });
    lenis.on('scroll', () => {
      ScrollTrigger.update();
    });
    const l = lenis;
    gsap.ticker.add((time) => {
      l.raf(time * 1000);
    });
    gsap.ticker.lagSmoothing(0);
  }

  // The page's own entrance, started by the curtain when it is nearly gone.
  const heading = document.querySelector<HTMLElement>('[data-split]');
  const chars = heading && !reduced ? splitLetters(heading) : [];
  const followers = reduced
    ? []
    : Array.from(document.querySelectorAll<HTMLElement>('.hero__kicker, .hero__pitch, .hero__cta, .hero__art, .pagehead .lede'));
  if (chars.length > 0) gsap.set(chars, { yPercent: 115, rotate: 8 });
  if (followers.length > 0) gsap.set(followers, { y: 36, opacity: 0 });

  const curtain = startCurtain(reduced, () => {
    if (chars.length > 0) {
      gsap.to(chars, { yPercent: 0, rotate: 0, duration: 0.75, ease: 'back.out(1.6)', stagger: 0.028 });
    }
    if (followers.length > 0) {
      gsap.to(followers, { y: 0, opacity: 1, duration: 0.8, ease: 'power3.out', stagger: 0.09, delay: 0.25 });
    }
  });

  startMenu(lenis, reduced);
  startLinks(lenis, (then) => {
    curtain.cover(then);
  });
  if (!reduced) {
    startPan();
    startBand();
    startEntrances();
  }

  return {
    reduced,
    refresh() {
      if (!reduced) ScrollTrigger.refresh();
    },
  };
}
