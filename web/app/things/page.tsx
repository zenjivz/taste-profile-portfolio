import { entityRollup } from '../db';
import { CountUp, Reveal, Words } from '../motion';

export const dynamic = 'force-dynamic';

type Rollup = ReturnType<typeof entityRollup>['products'][number];

function Column({
  heading,
  note,
  rows,
}: {
  heading: string;
  note: string;
  rows: Rollup[];
}) {
  const max = Math.max(1, ...rows.map((r) => r.reel_count));
  return (
    <div className="ledger">
      <div className="ledger-head">
        <h2 className="display">
          <Words text={heading} />
        </h2>
        <span className="meta">{note}</span>
      </div>
      {rows.length === 0 ? (
        <Reveal className="notice">
          <div className="meta" style={{ marginBottom: '0.4rem' }}>
            Nothing resolved yet
          </div>
          Run <code>python -m ingest --backfill entities</code> to build this from reels
          already in the database. It costs no model calls — the resolver is deterministic.
        </Reveal>
      ) : (
        rows.map((r, i) => (
          <Reveal className="graph-row wide-count" key={r.id} delay={i % 6}>
            <a
              className="graph-row-label"
              href={`/search?q=${encodeURIComponent(`"${r.label}"`)}`}
              title={`Find the reels that mention ${r.label}`}
            >
              {r.label}
            </a>
            <div
              className="graph-bar"
              style={{ width: `${(r.reel_count / max) * 100}%` }}
            />
            <span className="graph-row-count meta">
              {r.reel_count} {r.reel_count === 1 ? 'reel' : 'reels'}
            </span>
          </Reveal>
        ))
      )}
    </div>
  );
}

export default function Things() {
  const { products, places, rawProducts, rawPlaces } = entityRollup();
  const recommended = products.filter((p) => p.reel_count > 1).length;

  return (
    <main>
      <div className="masthead-block">
        <h1 className="display">
          <Words text="Things" />
        </h1>
        <Reveal as="p" className="lede" delay={3}>
          Every product and place the classifier found, collapsed onto canonical names and
          counted. A thing named by several reels is a recommendation; a thing named once
          is a mention.
        </Reveal>
      </div>

      <div className="band band-3">
        <Reveal as="div" className="band-cell" delay={0}>
          <CountUp value={products.length} />
          <div className="meta">Products</div>
        </Reveal>
        <Reveal as="div" className="band-cell" delay={1}>
          <CountUp value={recommended} />
          <div className="meta">Named more than once</div>
        </Reveal>
        <Reveal as="div" className="band-cell" delay={2}>
          <CountUp value={places.length} />
          <div className="meta">Places</div>
        </Reveal>
      </div>

      <Column
        heading="Products"
        note={`from ${rawProducts} reels that named one`}
        rows={products}
      />
      <Column
        heading="Places"
        note={`from ${rawPlaces} reels that named one`}
        rows={places}
      />
    </main>
  );
}
