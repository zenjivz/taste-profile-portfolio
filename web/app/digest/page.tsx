import { CountUp, Reveal, Words } from '../motion';
import { reels, shortDate, thumbnails, title, type Reel } from '../db';

function ReelRow({
  r,
  i,
  thumb,
  withThumb,
}: {
  r: Reel;
  i: number;
  thumb?: string;
  withThumb: boolean;
}) {
  return (
    <Reveal className={withThumb ? 'hit has-thumb' : 'hit'} delay={i % 6}>
      {withThumb &&
        (thumb ? (
          // Reviewed local copy of a frame stored by the pipeline.
          // eslint-disable-next-line @next/next/no-img-element
          <img className="hit-thumb" src={thumb} alt="" loading="lazy" />
        ) : (
          <div className="hit-thumb is-empty" />
        ))}
      <div>
        <a className="hit-title" href={`/reel/${r.shortcode}`}>
          {title(r)}
        </a>
        <div className="hit-meta meta">
          {r.shared_at && <span>{shortDate(r.shared_at)}</span>}
          <a href={r.url} target="_blank" rel="noreferrer noopener">
            original
          </a>
        </div>
        {r.summary && <p className="hit-snippet">{r.summary}</p>}
      </div>
    </Reveal>
  );
}

export default function Digest() {
  const sample = reels();
  const thumbs = thumbnails();
  return (
    <main>
      <div className="masthead-block">
        <h1 className="display"><Words text="Digest" /></h1>
        <Reveal as="p" className="lede" delay={3}>
          Revisit the saved reels in this demo. Open a reel to see its stored model summary, labels and available evidence.
        </Reveal>
      </div>
      <div className="band band-3">
        <Reveal as="div" className="band-cell" delay={0}>
          <CountUp value={sample.length} />
          <div className="meta">Reels in the demo</div>
        </Reveal>
      </div>
      <div className="ledger">
        <div className="ledger-head">
          <h2 className="display"><Words text="Saved reels" /></h2>
          <span className="meta">{sample.length} in this snapshot</span>
        </div>
        {sample.map((r, i) => <ReelRow key={r.id} r={r} i={i} thumb={thumbs.get(r.id)} withThumb={thumbs.size > 0} />)}
      </div>
    </main>
  );
}
