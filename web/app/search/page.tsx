// Original search renderer, backed by the isolated demo corpus.
import { Reveal, Words } from '../motion';
import { authorName, search, shortDate, title } from '../db';

export const dynamic = 'force-dynamic';

/**
 * Interpret only the highlight markers. React escapes the content of both the
 * highlighted and plain segments, including captions and other imported text.
 */
function Snippet({ html }: { html: string }) {
  const parts = html.split(/<b>(.*?)<\/b>/gis);
  return (
    <p className="hit-snippet">
      {parts.map((part, index) => (index % 2 === 0 ? part : <b key={index}>{part}</b>))}
    </p>
  );
}

export default async function Search({
  searchParams,
}: {
  searchParams: Promise<{ q?: string | string[] }>;
}) {
  const { q: input } = await searchParams;
  const q = typeof input === 'string' ? input.trim().slice(0, 240) : '';
  const result = search(q);
  const hits = result.hits;

  return (
    <main>
      <div className="masthead-block">
        <h1 className="display">
          <Words text="Search" />
        </h1>
        <Reveal as="p" className="lede" delay={3}>
          Search the saved headlines, labels, products, places and available text across {result.total} demo reels.
          A match in a headline counts for more than a passing mention in speech.
        </Reveal>
      </div>

      {/* GET, so a search is a URL: shareable, bookmarkable, and back works. */}
      <form className="searchbar" method="get" action="/search">
        <input
          type="search"
          name="q"
          defaultValue={q}
          placeholder="coffee grinder, tokyo, editing…"
          aria-label="Search your reels"
          autoFocus
        />
        <button className="button-quiet" type="submit">
          Find
        </button>
      </form>

      {q && hits.length === 0 && (
        <Reveal className="notice">
          <div className="meta" style={{ marginBottom: '0.4rem' }}>
            Nothing matched “{q}”
          </div>
          Try a broader word or <a href="/search">browse all demo reels</a>.
        </Reveal>
      )}

      {hits.length > 0 && (
        <div className="ledger">
          <div className="ledger-head">
            <h2 className="display">
              <Words text={`${hits.length} ${hits.length === 1 ? 'reel' : 'reels'}`} />
            </h2>
            <span className="meta">{q ? 'Best match first' : 'Demo collection'}</span>
          </div>

          {hits.map((h, i) => (
            <Reveal className="hit" key={h.id} delay={i % 6}>
              <a className="hit-title" href={`/reel/${h.shortcode}`}>
                {title(h)}
              </a>
              <div className="hit-meta meta">
                {h.shared_at && <span>{shortDate(h.shared_at)}</span>}
                {h.author && <span>{authorName(h.author)}</span>}
                {h.media_kind && h.media_kind !== 'video' && <span>{h.media_kind}</span>}
                {q && <span>score {h.rank.toFixed(3)}</span>}
              </div>
              {h.snippet && <Snippet html={h.snippet} />}
              {/* Compared against 0 rather than used as a truthy length: `0 || 0` is 0,
                  and React renders a bare 0 as the text "0". */}
              {((h.products?.length ?? 0) > 0 || (h.places?.length ?? 0) > 0) && (
                <div className="chips">
                  {(h.products ?? []).map((p) => (
                    <span className="chip" key={`p-${p}`}>
                      {p}
                    </span>
                  ))}
                  {(h.places ?? []).map((p) => (
                    <span className="chip" key={`l-${p}`}>
                      {p}
                    </span>
                  ))}
                </div>
              )}
            </Reveal>
          ))}
        </div>
      )}

      {!q && (
        <Reveal className="notice">
          <div className="meta" style={{ marginBottom: '0.4rem' }}>
            What this can answer
          </div>
          Try a product, place, or phrase from a video. Search also accepts quoted phrases,
          <code>OR</code>, and <code>-exclusions</code>.
        </Reveal>
      )}
    </main>
  );
}
