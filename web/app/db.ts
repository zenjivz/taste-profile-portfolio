import 'server-only';

import snapshot from '../data/demo.json';

export type Reel = {
  id: string;
  shortcode: string;
  url: string;
  headline: string | null;
  summary: string | null;
  caption: string | null;
  transcript: string | null;
  on_screen_text: string | null;
  author: string | null;
  products: string[];
  places: string[];
  media_kind: string | null;
  duration_s: number | null;
  posted_date: string | null;
  keyframe_count: number;
  shared_at: string | null;
  provenance: Record<string, string>;
  cost_usd?: string;
  cost_detail?: Record<string, { model: string | null; usd: number | null }>;
  text_availability: Record<'caption' | 'transcript' | 'on_screen_text', 'shown' | 'withheld' | 'not-stored'>;
};

type Entity = { kind: 'product' | 'place'; label: string };
type Frame = { idx: number; timestamp_s: number | null; src: string | null };
type Entry = { reel: Reel; labels: string[]; entities: Entity[]; frames: Frame[] };

const entries: Entry[] = (snapshot as { reels: Entry[] }).reels;
const entryByCode = new Map(entries.map((entry) => [entry.reel.shortcode, entry]));
const clusterLabels = [...new Set(entries.flatMap(({ labels }) => labels))];

function framePath(shortcode: string, frame: Frame): string | null {
  if (!/^[A-Za-z0-9_-]{11}$/.test(shortcode) || !Number.isInteger(frame.idx) || frame.idx < 0) return null;
  const path = `demo-frames/${shortcode}/${frame.idx}.jpg`;
  return frame.src === path || frame.src === `/${path}` ? `/${path}` : null;
}

export function reels() {
  return entries.map(({ reel }) => reel);
}

export function graphRows() {
  return {
    reels: reels(),
    clusters: clusterLabels.map((label) => ({ id: label, label })),
    links: entries.flatMap(({ reel, labels }) => labels.map((label) => ({ reel_id: reel.id, cluster_id: label }))),
  };
}

export function reelDetail(shortcode: string) {
  const found = entryByCode.get(shortcode);
  if (!found) return null;
  const { reel, labels, entities } = found;
  const mine = new Set(labels);
  const related = entries.filter((entry) => entry !== found)
    .map((entry) => ({ ...entry.reel, shared_labels: entry.labels.filter((label) => mine.has(label)).length }))
    .filter((entry) => entry.shared_labels > 0)
    .sort((a, b) => b.shared_labels - a.shared_labels || title(a).localeCompare(title(b), 'en'))
    .slice(0, 6);
  const frames = [...found.frames].sort((a, b) => a.idx - b.idx).flatMap((frame) => {
    const src = framePath(shortcode, frame);
    return src ? [{ ...frame, src }] : [];
  });
  return { reel, labels: [...labels].sort(), entities, frames, related };
}

export function thumbnails() {
  const thumbs = new Map<string, string>();
  for (const { reel, frames } of entries) {
    const available = [...frames].sort((a, b) => a.idx - b.idx)
      .map((frame) => framePath(reel.shortcode, frame)).filter((src): src is string => src !== null);
    if (available.length) thumbs.set(reel.id, available[Math.floor(available.length / 2)]);
  }
  return thumbs;
}

export function entityRollup() {
  const counts = new Map<string, Entity & { id: string; reel_count: number }>();
  for (const { entities } of entries) {
    const seen = new Set<string>();
    for (const entity of entities) {
      const id = `${entity.kind}:${entity.label}`;
      if (seen.has(id)) continue;
      seen.add(id);
      const row = counts.get(id) ?? { ...entity, id, reel_count: 0 };
      row.reel_count++;
      counts.set(id, row);
    }
  }
  const rows = [...counts.values()].sort((a, b) => b.reel_count - a.reel_count || a.label.localeCompare(b.label, 'en'));
  return {
    products: rows.filter((row) => row.kind === 'product'),
    places: rows.filter((row) => row.kind === 'place'),
    rawProducts: entries.filter(({ reel }) => reel.products.length).length,
    rawPlaces: entries.filter(({ reel }) => reel.places.length).length,
  };
}

const word = /[\p{L}\p{N}]+/gu;
const words = (text: string) => Array.from(text.normalize('NFKC').toLocaleLowerCase('en').matchAll(word), ([w]) => w);

// The demo keeps the app's phrase, exclusion and OR controls with a local ranking over
// the shareable fields. The production index still runs in Postgres and is never called.
export function search(q: string) {
  const groups: { terms: string[]; excluded: boolean }[][] = [[]];
  const atoms = /(-)?(?:"([^"\r\n]*)"|([^\s"]+))/gu;
  for (const [, minus, phrase, atom] of q.matchAll(atoms)) {
    if (!minus && !phrase && atom?.toUpperCase() === 'OR' && groups.at(-1)!.length > 0) {
      groups.push([]);
      continue;
    }
    const terms = words(phrase ?? atom ?? '');
    if (!terms.length) continue;
    if (phrase !== undefined) groups.at(-1)!.push({ terms, excluded: !!minus });
    else for (const term of terms) groups.at(-1)!.push({ terms: [term], excluded: !!minus });
  }
  const clauses = groups.filter((group) => group.length > 0);
  const matches = (haystack: string[], needle: string[]) => haystack.some((_, i) =>
    needle.every((value, j) => value === haystack[i + j]));
  const highlights = new Set(clauses.flatMap((group) => group.filter((term) => !term.excluded).flatMap((term) => term.terms)));

  const hits = entries.flatMap(({ reel, labels, entities }) => {
    const fields = [
      [1, reel.headline], [1, reel.summary], [0.8, labels.join(' ')],
      [0.4, [...reel.products, ...reel.places, ...entities.map((e) => e.label)].join(' ')],
      [0.4, reel.caption], [0.2, reel.on_screen_text], [0.1, reel.transcript],
      [0.2, reel.author],
    ] as const;
    const indexed = fields.map(([weight, text]) => ({ weight, tokens: words(text ?? '') }));
    let rank = 0;
    for (const group of clauses) {
      let score = 0;
      let accepted = true;
      for (const { terms, excluded } of group) {
        const best = Math.max(0, ...indexed.filter(({ tokens }) => matches(tokens, terms)).map(({ weight }) => weight));
        if (excluded ? best > 0 : best === 0) {
          accepted = false;
          break;
        }
        if (!excluded) score += best;
      }
      if (accepted) rank = Math.max(rank, score || 0.01);
    }
    if (clauses.length && rank === 0) return [];
    const readable = [reel.headline, reel.summary, reel.caption].filter(Boolean).join(' · ');
    const snippet = readable.split(/\s+/u).slice(0, 34).join(' ').replace(word, (token) =>
      highlights.has(token.normalize('NFKC').toLocaleLowerCase('en')) ? `<b>${token}</b>` : token);
    return [{ ...reel, rank, snippet }];
  });

  return {
    hits: hits.sort((a, b) => b.rank - a.rank || title(a).localeCompare(title(b), 'en')),
    total: entries.length,
  };
}

// Same display rule as the protected app.
export function title(reel: Pick<Reel, 'headline' | 'summary' | 'shortcode'>): string {
  const headline = reel.headline?.trim();
  if (headline) return headline;
  const summary = reel.summary?.trim();
  return summary ? summary.length > 64 ? `${summary.slice(0, 63)}.` : summary : reel.shortcode;
}

export function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
}

export function authorName(author: string) {
  return /^[A-Za-z0-9_.]{1,30}$/.test(author) ? `@${author}` : author;
}
