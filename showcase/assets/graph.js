// Canvas layout, drawing and gestures adapted from Taste Profile's web/app/graph/canvas.tsx.
// The static demo owns DOM state and requires no runtime framework or data service.

const DEFAULT_FORCES = { repel: 2600, link: 0.26, distance: 32, center: 0.04 };

const FORCE_RANGE = {
  center: [0.005, 0.12, 0.005],
  repel: [600, 9000, 100],
  link: [0.04, 0.8, 0.02],
  distance: [14, 90, 2],
};

const FORCE_LABEL = {
  center: 'Centre force',
  repel: 'Repel force',
  link: 'Link force',
  distance: 'Link distance',
};

const FORCE_KEY = 'taste-graph-forces';

/* --------------------------------------------------------------- simulation */

const DAMPING = 0.82;
/** 262 ticks from 1 to ALPHA_MIN — about four and a half seconds of settle at 60fps. */
const ALPHA_DECAY = 0.978;
const ALPHA_MIN = 0.003;
/**
 * Gravity is anisotropic, so the layout settles into the stage's shape.
 *
 * Isotropic gravity makes a circle whatever shape the canvas is, so widening the stage
 * alone buys margins rather than graph — which is the whole reason this exists. The
 * weaker axis is scaled by the aspect ratio raised to GRAVITY_ASPECT_POWER so the
 * graph follows the shape of the stage.
 *
 * Both axes are scaled, not just x: a phone is a tall box, and only ever weakening the
 * horizontal pull would lay a wide graph into it and leave the slack at top and bottom.
 *
 * Floored because the ratio is unbounded as a stage gets more extreme, and a pull near
 * zero stops being gravity: orphans would wander off the edge, which is the one thing
 * gravity is here to prevent.
 */
const GRAVITY_AXIS_MIN = 0.12;
const GRAVITY_ASPECT_POWER = 1.5;
/** Ticks run headlessly before the first paint when motion is reduced, or when the tab is
 *  hidden and rAF never fires. Enough for the layout to be settled rather than a hairball. */
const SETTLE_TICKS = 300;
/** How long to wait for a single animation frame before assuming none is coming. */
const FAILSAFE_MS = 2500;
/**
 * Below this many nodes the repulsion pass is all-pairs with no distance cutoff.
 *
 * The cutoff this replaces was the reason disconnected components used to pile up in the
 * middle: nothing pushed them apart once they were further apart than the cutoff, so
 * gravity won and the layout became one blob.
 */
const ALL_PAIRS_MAX = 900;
const FAR_RANGE = 900;

const MIN_SCALE = 0.2;
const MAX_SCALE = 6;
const MAX_FIT_SCALE = 3.5;
/** Pointer travel, in screen pixels, above which a press is a drag and not a click. */
const CLICK_SLOP = 4;
/** Per-frame fraction of the remaining distance the camera closes. ~0.22 reads as a
 *  glide; higher snaps, lower feels like the page is lagging behind the input. */
const CAMERA_EASE = 0.22;
/** Same, for the hover highlight. Obsidian fades its dimming rather than switching it. */
const FADE_EASE = 0.25;
const DIM = 0.36;

/** Reel titles fade in as the reader zooms beyond the fitted overview. */
const REEL_LABEL_FADE = [1.28, 1.65];

function radiusOf(n) {
  // Square root, not linear: a 40-member cluster should read as bigger than a 10-member
  // one, not as four of it.
  return n.kind === 'cluster' ? 3.2 + Math.sqrt(n.deg) * 2.2 : 2.6;
}

/** Golden-angle spiral. Deterministic on purpose: a reload should settle into the same
 *  picture, so the graph can be recognised rather than re-read every visit. */
const GOLDEN = Math.PI * (3 - Math.sqrt(5));

function seed(nodes) {
  return nodes.map((n, i) => {
    const a = i * GOLDEN;
    const d = 14 * Math.sqrt(i);
    return {
      x: Math.cos(a) * d,
      y: Math.sin(a) * d,
      vx: 0,
      vy: 0,
      r: radiusOf(n),
      charge: n.kind === 'cluster' ? 1 + Math.sqrt(n.deg) * 0.55 : 1,
    };
  });
}

function buildLinks(nodes, edges) {
  return edges.map(([a, b]) => {
    const da = Math.max(nodes[a].deg, 1);
    const db = Math.max(nodes[b].deg, 1);
    return { strength: 1 / Math.min(da, db), bias: da / (da + db) };
  });
}

function tick(
  bodies,
  edges,
  links,
  nodes,
  alpha,
  gravity,
  f,
) {
  const n = bodies.length;
  const range = n <= ALL_PAIRS_MAX ? Infinity : FAR_RANGE;
  const r2 = range * range;

  for (let i = 0; i < n; i++) {
    const a = bodies[i];
    for (let j = i + 1; j < n; j++) {
      const b = bodies[j];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d2 = dx * dx + dy * dy;
      if (d2 > r2) continue;
      // Coincident nodes have no direction to separate along. Nudging by index keeps the
      // result deterministic, where a random jitter would make the layout unrepeatable.
      const safe = d2 < 1 ? 1 : d2;
      const inv = 1 / Math.sqrt(safe);
      const fo = (f.repel * alpha * a.charge * b.charge) / safe;
      const fx = (d2 < 1 ? Math.cos(i * GOLDEN) : dx * inv) * fo;
      const fy = (d2 < 1 ? Math.sin(i * GOLDEN) : dy * inv) * fo;
      a.vx -= fx;
      a.vy -= fy;
      b.vx += fx;
      b.vy += fy;
    }
  }

  for (let e = 0; e < edges.length; e++) {
    const [ri, ci] = edges[e];
    const a = bodies[ri];
    const b = bodies[ci];
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const d = Math.sqrt(dx * dx + dy * dy) || 0.001;
    // A big cluster needs a longer spoke or its members land on top of each other.
    const want = f.distance + Math.sqrt(nodes[ci].deg) * 4;
    const l = ((d - want) / d) * f.link * links[e].strength * alpha;
    const bias = links[e].bias;
    b.vx -= dx * l * bias;
    b.vy -= dy * l * bias;
    a.vx += dx * l * (1 - bias);
    a.vy += dy * l * (1 - bias);
  }

  for (const b of bodies) {
    b.vx -= b.x * f.center * gravity[0] * alpha;
    b.vy -= b.y * f.center * gravity[1] * alpha;
    b.vx *= DAMPING;
    b.vy *= DAMPING;
    b.x += b.vx;
    b.y += b.vy;
  }
}

function readPalette(el) {
  const cs = getComputedStyle(el);
  const v = (name) => cs.getPropertyValue(name).trim();
  return {
    paper: v('--paper'),
    ink: v('--ink'),
    muted: v('--muted'),
    faint: v('--faint'),
    rule: v('--rule'),
    ruleStrong: v('--rule-strong'),
    wait: v('--wait'),
  };
}

function prefersReduced() {
  return (
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

function loadForces() {
  if (typeof window === 'undefined') return DEFAULT_FORCES;
  try {
    const raw = window.localStorage.getItem(FORCE_KEY);
    if (!raw) return DEFAULT_FORCES;
    const saved = JSON.parse(raw);
    const out = { ...DEFAULT_FORCES };
    for (const k of Object.keys(DEFAULT_FORCES)) {
      const [min, max] = FORCE_RANGE[k];
      const n = saved[k];
      // Clamped rather than trusted: this is the one input here that survives a reload,
      // and a value outside the slider's range would be unreachable from the panel that
      // is supposed to fix it.
      if (typeof n === 'number' && Number.isFinite(n)) out[k] = Math.min(max, Math.max(min, n));
    }
    return out;
  } catch {
    // Private windows and blocked site data both throw on read. A graph is not worth a
    // crash, and the defaults are a perfectly good answer.
    return DEFAULT_FORCES;
  }
}


function createGraph(canvas, nodes, edges, state, adjacency, select) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;

  const bodies = seed(nodes);
  const links = buildLinks(nodes, edges);
  /** Current lit-ness per node, eased toward DIM or 1. */
  const lit = new Float32Array(nodes.length).fill(1);

  let width = 0;
  let height = 0;
  let alpha = 1;

  // Two cameras: where we are, and where we are going. Every indirect move — the wheel,
  // Fit, a resize — sets the target and lets the loop glide there, which is most of what
  // "smooth" means on this page. Direct manipulation (dragging the background, pinching)
  // moves both at once, because a hand on the canvas must not have anything to catch up
  // with.
  let scale = 1;
  let tx = 0;
  let ty = 0;
  let toScale = 1;
  let toTx = 0;
  let toTy = 0;
  let fittedScale = 1;

  let hover = null;
  let frame = 0;
  /** Set by the first animation frame that actually runs. See the failsafe below. */
  let animated = false;

  const reduced = prefersReduced();
  // Under a reduced-motion preference the camera and the highlight jump rather than
  // glide. The simulation already runs to a standstill before the first paint there, so
  // easing these would be the only movement left on the page — and the one the
  // preference most clearly asks not to see.
  const camEase = reduced ? 1 : CAMERA_EASE;
  const fadeEase = reduced ? 1 : FADE_EASE;

  /** Recomputed on resize from the stage's aspect. See GRAVITY_AXIS_MIN. */
  const gravity = () => {
    if (!width || !height) return [1, 1];
    const k = (height / width) ** GRAVITY_ASPECT_POWER;
    const clamp = (n) => Math.max(GRAVITY_AXIS_MIN, Math.min(1, n));
    return [clamp(k), clamp(1 / k)];
  };

  const step = () => tick(bodies, edges, links, nodes, alpha, gravity(), state.forces);

  /* ------------------------------------------------------------- geometry */

  const toWorld = (sx, sy) => ({ x: (sx - tx) / scale, y: (sy - ty) / scale });

  function pick(sx, sy) {
    const p = toWorld(sx, sy);
    let best = null;
    let bestD = Infinity;
    for (let i = 0; i < bodies.length; i++) {
      const b = bodies[i];
      const dx = p.x - b.x;
      const dy = p.y - b.y;
      const d = Math.sqrt(dx * dx + dy * dy);
      // Generous target: a 3px reel dot is unhittable on a phone at true size.
      const reach = Math.max(b.r + 6, 11 / scale);
      if (d < reach && d < bestD) {
        best = i;
        bestD = d;
      }
    }
    return best;
  }

  /** Frame the whole layout. Animated unless asked to snap, which only the very first
   *  layout does — there is nothing to glide from before the first paint. */
  function fit(snap = false) {
    if (!bodies.length || !width || !height) return;
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const b of bodies) {
      minX = Math.min(minX, b.x - b.r);
      minY = Math.min(minY, b.y - b.r);
      maxX = Math.max(maxX, b.x + b.r);
      maxY = Math.max(maxY, b.y + b.r);
    }
    const pad = Math.min(58, Math.max(32, Math.min(width, height) * 0.1));
    const sx = (width - pad * 2) / Math.max(maxX - minX, 1);
    const sy = (height - pad * 2) / Math.max(maxY - minY, 1);
    fittedScale = Math.min(MAX_FIT_SCALE, Math.max(MIN_SCALE, Math.min(sx, sy)));
    toScale = fittedScale;
    toTx = width / 2 - ((minX + maxX) / 2) * toScale;
    toTy = height / 2 - ((minY + maxY) / 2) * toScale;
    if (snap) {
      scale = toScale;
      tx = toTx;
      ty = toTy;
    }
  }

  function cameraBusy() {
    return (
      Math.abs(toScale - scale) > 1e-4 ||
      Math.abs(toTx - tx) > 0.25 ||
      Math.abs(toTy - ty) > 0.25
    );
  }

  function easeCamera() {
    if (!cameraBusy()) {
      scale = toScale;
      tx = toTx;
      ty = toTy;
      return;
    }
    scale += (toScale - scale) * camEase;
    tx += (toTx - tx) * camEase;
    ty += (toTy - ty) * camEase;
  }

  function litTarget(i) {
    const q = state.query;
    if (q) return nodes[i].label.toLowerCase().includes(q) ? 1 : DIM;
    const focus = hover ?? state.selected;
    if (focus === null) return 1;
    if (i === focus) return 1;
    return adjacency[focus].includes(i) ? 1 : DIM;
  }

  function fadeBusy() {
    for (let i = 0; i < lit.length; i++) {
      if (Math.abs(litTarget(i) - lit[i]) > 0.01) return true;
    }
    return false;
  }

  function easeFade() {
    for (let i = 0; i < lit.length; i++) {
      const t = litTarget(i);
      lit[i] += (t - lit[i]) * fadeEase;
      if (Math.abs(t - lit[i]) <= 0.01) lit[i] = t;
    }
  }

  /* ---------------------------------------------------------------- paint */

  const ramp = (from, to, value) =>
    Math.max(0, Math.min(1, (value - from) / (to - from)));

  function draw() {
    // Read per paint rather than cached at setup. A cached palette went stale the first
    // time the colour scheme changed under it — the page turned light and the canvas
    // stayed a dark rectangle, because the only thing that would have refreshed it was a
    // media-query listener that does not fire in every environment that can change the
    // scheme. Custom properties are a style read, not a layout read, so this is cheap and
    // it cannot drift.
    const palette = readPalette(canvas);
    const font = getComputedStyle(document.body).fontFamily;
    const focus = hover ?? state.selected;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = palette.paper;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    const dpr = canvas.width / (width || 1);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Edges first, so a node never has a line drawn across its face. An edge is only
    // bright when both of its ends are: hovering a hub lights its own spokes and leaves
    // its neighbours' other spokes dim, which is what makes one node's neighbourhood
    // legible inside a tangle.
    ctx.lineWidth = Math.max(0.5, Math.min(1.4, scale));
    for (const [a, b] of edges) {
      const incident = focus !== null && (a === focus || b === focus);
      ctx.strokeStyle = incident ? palette.ruleStrong : palette.rule;
      ctx.globalAlpha = Math.min(lit[a], lit[b]);
      ctx.beginPath();
      ctx.moveTo(bodies[a].x * scale + tx, bodies[a].y * scale + ty);
      ctx.lineTo(bodies[b].x * scale + tx, bodies[b].y * scale + ty);
      ctx.stroke();
    }

    for (let i = 0; i < bodies.length; i++) {
      const b = bodies[i];
      const node = nodes[i];
      const x = b.x * scale + tx;
      const y = b.y * scale + ty;
      // World-space, with a floor so nothing vanishes when zoomed out. Zooming in has to
      // magnify the graph rather than only spread it, or the canvas stops behaving like
      // a map of somewhere and starts behaving like a diagram that got bigger.
      const r = Math.max(b.r * scale, 1.5);
      ctx.globalAlpha = lit[i];

      if (node.kind === 'cluster') {
        // Filled: a cluster is structure.
        ctx.fillStyle = palette.ink;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fill();
      } else if (r >= 3.6) {
        // Hollow: a reel is a leaf. Orphans — no label at all — are the only place hue
        // appears, because they are a status: the review queue, drawn as a halo.
        ctx.fillStyle = palette.paper;
        ctx.strokeStyle = node.deg === 0 ? palette.wait : palette.muted;
        ctx.lineWidth = node.deg === 0 ? 1.6 : 1.2;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      } else {
        // Under about 4px a ring and its hole are the same grey blob, so the ring is
        // spent rather than drawn badly. The distinction it carries is still there in
        // size and in the label; it comes back the moment there is room for it.
        ctx.fillStyle = node.deg === 0 ? palette.wait : palette.muted;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fill();
      }

      if (i === focus) {
        ctx.strokeStyle = palette.ink;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(x, y, r + 5, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Labels fade in as the camera comes down. Hovered and matching labels stay visible
    // at any zoom.
    const reelFade = ramp(REEL_LABEL_FADE[0], REEL_LABEL_FADE[1], scale / fittedScale);
    const searching = !!state.query;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    for (let i = 0; i < bodies.length; i++) {
      const node = nodes[i];
      const isCluster = node.kind === 'cluster';
      const named = i === focus || (searching && lit[i] > 0.5);
      const fade = named || isCluster ? 1 : reelFade;
      const a = fade * lit[i];
      if (a < 0.03) continue;
      const b = bodies[i];
      const x = b.x * scale + tx;
      const y = b.y * scale + ty + Math.max(b.r * scale, 1.5) + 5;
      ctx.globalAlpha = a;
      ctx.font = `${isCluster ? 600 : 400} ${isCluster ? 12 : 11}px ${font}`;
      ctx.fillStyle = isCluster ? palette.ink : palette.muted;
      // A halo in paper colour keeps a label legible where it crosses an edge, without
      // drawing a box that would add furniture to a page made of hairlines.
      ctx.strokeStyle = palette.paper;
      ctx.lineWidth = 3;
      ctx.lineJoin = 'round';
      ctx.strokeText(node.label, x, y);
      ctx.fillText(node.label, x, y);
    }

    ctx.globalAlpha = 1;
  }

  /* ----------------------------------------------------------------- loop */

  const busy = () => alpha > ALPHA_MIN || cameraBusy() || fadeBusy();

  function loop() {
    frame = 0;
    animated = true;
    if (alpha > ALPHA_MIN) {
      step();
      alpha *= ALPHA_DECAY;
    }
    easeCamera();
    easeFade();
    draw();
    if (busy()) frame = requestAnimationFrame(loop);
  }

  /** Start the loop if it is not already running. Safe to call for anything that might
   *  need animating; if nothing does, it costs exactly one repaint. */
  function kick() {
    if (!frame) frame = requestAnimationFrame(loop);
  }

  /**
   * Repaint without scheduling — used only where a frame of latency would be felt,
   * which is panning and pinching. Laying out a few hundred nodes costs well under a
   * frame, and a rAF here would mean the gesture inherits the failure below: no frames,
   * no paint.
   */
  function repaint() {
    draw();
  }

  /* ------------------------------------------------------------- lifecycle */

  const resize = () => {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const first = width === 0;
    // A fullscreen toggle or a window resize changes the aspect, and the layout's
    // gravity is aspect-aware, so the settled shape is now wrong for the box. Re-settle
    // gently and re-frame — but only for a real change, or every scrollbar appearing
    // would throw away wherever the reader had zoomed to.
    const changed =
      !first &&
      (Math.abs(rect.width - width) > width * 0.15 ||
        Math.abs(rect.height - height) > height * 0.15);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = rect.width;
    height = rect.height;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    if (first) {
      // Settle before the first paint. A layout that arrives as a hairball and untangles
      // itself looks like a bug for the second it takes, and under reduced motion it is
      // the only pass there will be.
      const upfront = reduced ? SETTLE_TICKS : Math.round(SETTLE_TICKS / 2.5);
      for (let i = 0; i < upfront && alpha > ALPHA_MIN; i++) {
        step();
        alpha *= ALPHA_DECAY;
      }
      if (reduced) alpha = 0;
      fit(true);
    } else if (changed) {
      if (!reduced) alpha = Math.max(alpha, 0.35);
      fit();
      kick();
      return;
    }
    repaint();
  };

  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  resize();
  if (!reduced) kick();

  /*
   * Failsafe, for the same reason motion.tsx has one, and with more at stake.
   *
   * A page the browser is not compositing — a background tab, a prerender, a devtools
   * pane that is not on screen — gets no animation frames at all. Verified here: the
   * canvas sat at zero painted pixels indefinitely while the simulation waited for a
   * frame that was never going to arrive. Under a reveal that costs you an animation;
   * under a canvas it costs you the entire view, because there is no un-styled fallback
   * underneath a blank rectangle.
   *
   * The first paint is already synchronous, so this only finishes the layout: run out
   * the remaining settle and redraw, once, if no frame has run by now.
   */
  const failsafe = window.setTimeout(() => {
    if (animated || alpha <= ALPHA_MIN) return;
    while (alpha > ALPHA_MIN) {
      step();
      alpha *= ALPHA_DECAY;
    }
    fit(true);
    draw();
  }, FAILSAFE_MS);

  // draw() reads the palette itself, so this only has to ask for a repaint.
  const scheme = window.matchMedia('(prefers-color-scheme: dark)');
  const onScheme = () => repaint();
  scheme.addEventListener('change', onScheme);

  /* ---------------------------------------------------------- interaction */

  let dragNode = null;
  let panning = false;
  let last = { x: 0, y: 0 };
  let down = { x: 0, y: 0 };
  let moved = 0;
  const pointers = new Map();
  let pinch = 0;

  const local = (e) => {
    const rect = canvas.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  };

  const onDown = (e) => {
    // Throws NotFoundError if the pointer is already gone by the time the handler runs,
    // which is a lost capture and not a reason to drop the press on the floor.
    try {
      canvas.setPointerCapture(e.pointerId);
    } catch {
      /* not capturable — pan and drag still work, they just end at the canvas edge */
    }
    const p = local(e);
    pointers.set(e.pointerId, p);
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = Math.hypot(a.x - b.x, a.y - b.y);
      dragNode = null;
      panning = false;
      return;
    }
    down = p;
    last = p;
    moved = 0;
    dragNode = pick(p.x, p.y);
    panning = dragNode === null;
  };

  const onMove = (e) => {
    const p = local(e);
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, p);

    if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      zoomAt(mid.x, mid.y, d / pinch, true);
      pinch = d;
      return;
    }

    if (dragNode !== null) {
      const w = toWorld(p.x, p.y);
      const b = bodies[dragNode];
      b.x = w.x;
      b.y = w.y;
      b.vx = 0;
      b.vy = 0;
      moved += Math.hypot(p.x - last.x, p.y - last.y);
      last = p;
      // Dragging a node reheats the layout so its neighbours follow, which is the whole
      // reason to allow dragging: it is how you pull a cluster out of a tangle.
      alpha = Math.max(alpha, 0.3);
      kick();
      return;
    }

    if (panning) {
      const dx = p.x - last.x;
      const dy = p.y - last.y;
      // Both cameras, so the view tracks the hand exactly instead of easing behind it.
      tx += dx;
      ty += dy;
      toTx += dx;
      toTy += dy;
      moved += Math.hypot(dx, dy);
      last = p;
      repaint();
      return;
    }

    const h = pick(p.x, p.y);
    if (h !== hover) {
      hover = h;
      canvas.style.cursor = h === null ? 'grab' : 'pointer';
      kick();
    }
  };

  const onUp = (e) => {
    const p = local(e);
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = 0;

    const isClick = Math.hypot(p.x - down.x, p.y - down.y) <= CLICK_SLOP && moved <= CLICK_SLOP;
    if (isClick) {
      const hit = pick(p.x, p.y);
      // Clicking the selected node clears it, so there is always a way back out without
      // hunting for empty canvas — which on a dense graph there may not be.
      select(hit === state.selected ? null : hit);
    }
    dragNode = null;
    panning = false;
    kick();
  };

  function zoomAt(sx, sy, factor, instant = false) {
    const next = Math.min(MAX_SCALE, Math.max(MIN_SCALE, toScale * factor));
    if (next === toScale) return;
    // Keep the point under the cursor fixed; zooming toward the centre instead makes a
    // large graph impossible to explore. Anchored against the *target* camera, so a
    // burst of wheel events composes into one glide rather than fighting itself.
    toTx = sx - ((sx - toTx) / toScale) * next;
    toTy = sy - ((sy - toTy) / toScale) * next;
    toScale = next;
    if (instant) {
      scale = toScale;
      tx = toTx;
      ty = toTy;
      repaint();
      return;
    }
    kick();
  }

  const onWheel = (e) => {
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    // deltaMode 1 is lines and 2 is pages; a mouse that reports either sends numbers an
    // order of magnitude smaller than a trackpad's pixels, and treating them alike made
    // one notch of a wheel do nothing while a trackpad flick crossed the whole range.
    const px = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * 400 : e.deltaY;
    const d = Math.max(-120, Math.min(120, px));
    zoomAt(e.clientX - rect.left, e.clientY - rect.top, Math.exp(-d * 0.0014));
  };

  const onLeave = () => {
    if (hover !== null) {
      hover = null;
      kick();
    }
  };

  canvas.addEventListener('pointerdown', onDown);
  canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointercancel', onUp);
  canvas.addEventListener('pointerleave', onLeave);
  canvas.addEventListener('wheel', onWheel, { passive: false });

  // Exposed so the controls outside the canvas can drive it without lifting the whole
  // simulation into React state.
  return {
    fit: () => {
      fit();
      kick();
    },
    repaint: () => kick(),
    reheat: (to = 1) => {
      alpha = Math.max(alpha, to);
      kick();
      // Frames may never come; give the button an effect either way.
      if (!animated) {
        while (alpha > ALPHA_MIN) {
          step();
          alpha *= ALPHA_DECAY;
        }
        fit(true);
        draw();
      }
    },
  };
}

