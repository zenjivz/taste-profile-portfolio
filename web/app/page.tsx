import { authorName, reels, title } from './db';
import { CountUp, Reveal, Words } from './motion';

// Use the original Status layout, with a ledger of real archived outputs in place
// of the live ingest queue. No job status, timestamp, or cost is inferred.
export default function Home() {
  const snapshot = reels();
  const classified = snapshot.filter((r) => r.provenance.summary === 'derived.classifier').length;
  const keyframes = snapshot.reduce((count, r) => count + r.keyframe_count, 0);
  return (
    <main>
      <div className="masthead-block">
        <h1 className="display"><Words text="Pipeline status" /></h1>
        <Reveal as="p" className="lede" delay={3}>
          Explore nine saved reels and what Taste Profile extracted from them. This demo uses a fixed snapshot, so new shares and edits are unavailable.
        </Reveal>
      </div>

      <div className="band band-3">
        <Reveal as="div" className="band-cell" delay={0}>
          <CountUp value={snapshot.length} />
          <div className="meta">Reels ingested</div>
        </Reveal>
        <Reveal as="div" className="band-cell" delay={1}>
          <CountUp value={classified} />
          <div className="meta">Model summaries</div>
        </Reveal>
        <Reveal as="div" className="band-cell" delay={2}>
          <CountUp value={keyframes} />
          <div className="meta">Stored keyframes</div>
        </Reveal>
      </div>

      <section className="ledger">
        <div className="ledger-head"><div className="meta">Stored pipeline outputs</div></div>
        {snapshot.map((r, i) => (
          <Reveal as="article" key={r.id} className="row" delay={i % 6}>
            <div className="status" style={{ color: 'var(--ok)' }}>Saved</div>
            <div>
              <a className="row-link" href={`/reel/${r.shortcode}`}>{title(r)}</a>
              <div className="row-meta meta">{r.author ? `${authorName(r.author)} · ` : ''}{r.keyframe_count} stored keyframe{r.keyframe_count === 1 ? '' : 's'}</div>
            </div>
          </Reveal>
        ))}
      </section>
    </main>
  );
}
