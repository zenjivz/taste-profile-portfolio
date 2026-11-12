'use client';

/**
 * The motion layer. Dependency-free on purpose.
 *
 * This is a page you open when a share did not arrive, so motion has one job: make the
 * structure legible as it arrives, then get out of the way. Nothing here delays content,
 * nothing hijacks scrolling, and every entrance is under 700ms.
 *
 * Reveals are opt-in via a `js` class set in the document head. Without JavaScript the
 * hidden state never applies and the page renders plainly — a status page that shows
 * nothing because an observer failed to fire would be worse than one that never animated.
 */

import { useEffect, useRef, useState } from 'react';

const REDUCED = '(prefers-reduced-motion: reduce)';

function prefersReduced() {
  return typeof window !== 'undefined' && window.matchMedia(REDUCED).matches;
}

/**
 * Fires once, when the element first crosses into view.
 *
 * The failsafe timer is not paranoia. A hidden document reports no intersections at all —
 * verified: an observer on an element sitting at y=175 in a 720px viewport fired zero
 * callbacks in 1.2s while document.visibilityState was "hidden". So a page loaded into a
 * background tab, a restored session, or a prerender can reach the user having never run
 * a single callback, and since the reveal's resting state is opacity:0, the result is a
 * blank status page. Blank is the worst possible failure for the one screen you open when
 * something is already broken.
 *
 * 2.5s is chosen so the observer wins every race in normal use; the timer only ever
 * resolves things in environments where the observer was never going to.
 */
const FAILSAFE_MS = 2500;

function useInView<T extends HTMLElement>(rootMargin = '0px 0px -12% 0px') {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    // Reduced-motion visitors resolve immediately rather than waiting for a scroll that
    // may never come.
    if (prefersReduced() || typeof IntersectionObserver === 'undefined') {
      setSeen(true);
      return;
    }

    const io = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setSeen(true);
          io.disconnect();
        }
      },
      { rootMargin, threshold: 0.05 },
    );
    io.observe(el);

    const failsafe = setTimeout(() => setSeen(true), FAILSAFE_MS);

    // A tab that becomes visible should animate properly rather than wait out the timer.
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        io.unobserve(el);
        io.observe(el);
      }
    };
    document.addEventListener('visibilitychange', onVisible);

    return () => {
      io.disconnect();
      clearTimeout(failsafe);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [rootMargin]);

  return { ref, seen };
}

/**
 * Staggered rise. `delay` is in steps, not milliseconds, so a section keeps its rhythm
 * even if the base duration changes.
 */
export function Reveal({
  children,
  delay = 0,
  as: Tag = 'div',
  className = '',
  style,
  ...rest
}: {
  children: React.ReactNode;
  delay?: number;
  as?: any;
  className?: string;
  style?: React.CSSProperties;
  [k: string]: any;
}) {
  const { ref, seen } = useInView<HTMLDivElement>();
  return (
    <Tag
      ref={ref}
      className={`reveal ${seen ? 'in' : ''} ${className}`.trim()}
      // Merged rather than spread over: a caller passing style (the notice blocks pass a
      // border colour) would otherwise drop --d and silently lose its place in the stagger.
      style={{ '--d': delay, ...style } as React.CSSProperties}
      {...rest}
    >
      {children}
    </Tag>
  );
}

/**
 * Words rise from behind a clipping mask, one after another.
 *
 * The editorial move both reference sites lean on. Split by word rather than character:
 * per-character staggering on a serif this large reads as a gimmick, and it wrecks text
 * selection and screen-reader output. The whole string stays in an aria-label so assistive
 * tech hears one sentence, not eleven fragments.
 */
export function Words({
  text,
  className = '',
  delay = 0,
}: {
  text: string;
  className?: string;
  delay?: number;
}) {
  const { ref, seen } = useInView<HTMLSpanElement>('0px');
  const words = text.split(' ');
  return (
    <span ref={ref} className={`words ${seen ? 'in' : ''} ${className}`.trim()} aria-label={text}>
      {words.map((w, i) => (
        <span className="word" key={`${w}-${i}`} aria-hidden="true">
          <span className="word-i" style={{ '--d': i + delay } as React.CSSProperties}>
            {w}
          </span>
          {i < words.length - 1 ? ' ' : ''}
        </span>
      ))}
    </span>
  );
}

/**
 * Counts up to a figure once it is on screen.
 *
 * Eased rather than linear, and short: these are small integers, and a number that takes
 * a second to arrive at "2" is a number you have to wait to read.
 */
export function CountUp({ value, duration = 750 }: { value: number; duration?: number }) {
  const { ref, seen } = useInView<HTMLSpanElement>('0px');
  const [n, setN] = useState(0);

  useEffect(() => {
    if (!seen) return;
    if (prefersReduced() || value === 0) {
      setN(value);
      return;
    }
    let raf = 0;
    const t0 = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / duration);
      // easeOutExpo — fast commit, soft landing, matches the CSS easing elsewhere.
      const eased = p === 1 ? 1 : 1 - Math.pow(2, -10 * p);
      setN(Math.round(eased * value));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [seen, value, duration]);

  return (
    <span ref={ref} className="band-figure" data-zero={value === 0}>
      {n}
    </span>
  );
}

/** A hairline under the masthead that tracks read position. */
export function ScrollLine() {
  const [p, setP] = useState(0);
  useEffect(() => {
    if (prefersReduced()) return;
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        setP(max > 0 ? window.scrollY / max : 0);
      });
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(raf);
    };
  }, []);
  return <div className="scrollline" style={{ '--p': p } as React.CSSProperties} aria-hidden="true" />;
}
