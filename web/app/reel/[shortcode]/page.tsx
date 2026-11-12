// The original reel detail renderer, reading only from the demo snapshot.
import { notFound } from 'next/navigation';

import { Reveal, Words } from '../../motion';
import { authorName, reelDetail, shortDate, title } from '../../db';

export const dynamic = 'force-dynamic';

function Field({
  label,
  children,
  i = 0,
}: {
  label: string;
  children: React.ReactNode;
  i?: number;
}) {
  return (
    // Plain index, not `i % 6` like the ledgers: there are at most eight fields, so the
    // whole block lands inside half a second and the modulo would only make the last two
    // arrive before the two above them.
    <Reveal className="detail-field" delay={i}>
      <div className="meta detail-label">{label}</div>
      <div className="detail-value">{children}</div>
    </Reveal>
  );
}

export default async function ReelDetail({
  params,
}: {
  params: Promise<{ shortcode: string }>;
}) {
  const { shortcode } = await params;
  const data = reelDetail(shortcode);
  if (!data) notFound();
  const { reel, labels, entities, frames, related } = data;
  const products = entities.filter((e) => e.kind === 'product');
  const places = entities.filter((e) => e.kind === 'place');
  const stored = reel.keyframe_count;
  const textAvailability = (key: keyof typeof reel.text_availability) =>
    reel.text_availability[key] === 'withheld' ? 'Withheld from this preview.' : 'The pipeline did not store this field.';
  let f = 0;

  return (
    <main>
      <div className="masthead-block">
        <h1 className="display is-long">
          <Words text={title(reel)} />
        </h1>
        <Reveal as="div" className="hit-meta meta" delay={3}>
          {reel.shared_at && <span>Saved {shortDate(reel.shared_at)}</span>}
          {reel.author && <span>{authorName(reel.author)}</span>}
          {reel.media_kind && <span>{reel.media_kind}</span>}
          {reel.duration_s ? <span>{Math.round(reel.duration_s)}s</span> : null}
          {reel.posted_date && <span>Posted {shortDate(reel.posted_date)}</span>}
          <a href={reel.url} target="_blank" rel="noreferrer noopener">
            open on Instagram
          </a>
        </Reveal>
      </div>

      {labels.length > 0 && (
        <Reveal className="chips" delay={4}>
          {labels.map((l) => (
            <a className="chip" key={l} href={`/search?q=${encodeURIComponent(l)}`}>
              {l}
            </a>
          ))}
        </Reveal>
      )}

      {stored > 0 && <Reveal as="p" className="meta demo-frame-count" delay={5}>
        {frames.length === stored ? `${stored} stored keyframe${stored === 1 ? '' : 's'}` : `${frames.length} of ${stored} stored keyframes shown`}
      </Reveal>}
      {frames.length > 0 && (
        <Reveal className="filmstrip" delay={5}>
          {frames.map(({ src, idx, timestamp_s }) => (
            // This is the original filmstrip, pointed at reviewed local copies of the saved frames.
            // eslint-disable-next-line @next/next/no-img-element
            <img key={src} src={src} alt={`Keyframe ${idx + 1}${timestamp_s === null ? '' : ` at ${Number(timestamp_s.toFixed(2))} seconds`}`} loading="lazy" />
          ))}
        </Reveal>
      )}

      <div className="detail">
        {reel.summary && <Field label="Model summary" i={f++}>{reel.summary}</Field>}

        {(products.length > 0 || places.length > 0) && (
          <Field label="Things named" i={f++}>
            <div className="chips" style={{ marginTop: 0 }}>
              {products.map((p) => (
                <a
                  className="chip"
                  key={`p-${p.label}`}
                  href={`/search?q=${encodeURIComponent(`"${p.label}"`)}`}
                >
                  {p.label}
                </a>
              ))}
              {places.map((p) => (
                <a
                  className="chip"
                  key={`l-${p.label}`}
                  href={`/search?q=${encodeURIComponent(`"${p.label}"`)}`}
                >
                  {p.label}
                </a>
              ))}
            </div>
          </Field>
        )}

        <Field label="Creator caption" i={f++}>
          {reel.caption ? <div className="demo-caption">{reel.caption}</div> : <span className="meta">{textAvailability('caption')}</span>}
        </Field>
        <Field label="On screen (OCR)" i={f++}>
          {reel.on_screen_text ? <div className="demo-caption">{reel.on_screen_text}</div> : <span className="meta">{textAvailability('on_screen_text')}</span>}
        </Field>
        <Field label="Spoken transcript" i={f++}>
          {reel.transcript ? <div className="transcript">{reel.transcript}</div> : <span className="meta">{textAvailability('transcript')}</span>}
        </Field>

        <Field label="Provenance" i={f++}>
          <div className="provenance">
            {Object.entries(reel.provenance ?? {}).map(([field, source]) => (
              <div key={field}>
                <span className="meta">{field}</span>
                <span
                  className={source.startsWith('scraped.') ? 'source-scraped' : 'source'}
                >
                  {source}
                </span>
              </div>
            ))}
            {Object.keys(reel.provenance ?? {}).length === 0 && (
              <span className="meta">nothing recorded</span>
            )}
          </div>
        </Field>
        {reel.cost_usd !== undefined && (
          <Field label="Cost" i={f++}>
            <strong>${Number(reel.cost_usd).toFixed(4)}</strong>
            <div className="chips" style={{ marginTop: '0.5rem' }}>
              {Object.entries(reel.cost_detail ?? {}).map(([stage, detail]) => (
                <span className="chip" key={stage}>{stage}{detail.usd === null ? '' : ` $${detail.usd.toFixed(4)}`}{detail.model ? ` · ${detail.model}` : ''}</span>
              ))}
            </div>
          </Field>
        )}
      </div>

      <div className="ledger">
        <div className="ledger-head">
          <h2 className="display">
            <Words text="Related" />
          </h2>
          <span className="meta">
            By shared clusters in this demo
          </span>
        </div>
        {related.length === 0 ? (
          <Reveal className="notice">
            <div className="meta" style={{ marginBottom: '0.4rem' }}>
              Nothing related
            </div>
            This reel shares no saved cluster with another reel in this demo.
          </Reveal>
        ) : (
          related.map((r, i) => (
            <Reveal className="hit" key={r.id} delay={i % 6}>
              <a className="hit-title" href={`/reel/${r.shortcode}`}>
                {title(r)}
              </a>
              <div className="hit-meta meta">
                {r.shared_at && <span>{shortDate(r.shared_at)}</span>}
                {r.shared_labels !== undefined && (
                  <span>
                    {r.shared_labels} shared label{r.shared_labels === 1 ? '' : 's'}
                  </span>
                )}
              </div>
            </Reveal>
          ))
        )}
      </div>
    </main>
  );
}
