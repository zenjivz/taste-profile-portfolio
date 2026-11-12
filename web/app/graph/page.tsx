import { graphRows, title } from '../db';
import { CountUp, Reveal, Words } from '../motion';
import { GraphCanvas, type GraphEdge, type GraphNode } from './canvas';

export const dynamic = 'force-dynamic';

/** Reel labels are drawn on a canvas, so a full headline would paint over its neighbours. */
const LABEL_CHARS = 52;

function trim(text: string): string {
  const flat = text.replace(/\s+/g, ' ').trim();
  return flat.length <= LABEL_CHARS ? flat : `${flat.slice(0, LABEL_CHARS - 1)}.`;
}

function getData() {
  const { reels: reelRows, clusters: clusterRows, links: linkRows } = graphRows();

  // Clusters occupy the low indices so a node's kind is knowable from its index alone
  // during layout, without a string compare in the inner loop.
  const clusterIndex = new Map<string, number>();
  const nodes: GraphNode[] = [];
  const sortedClusters = [...clusterRows].sort((a, b) => a.label.localeCompare(b.label));
  for (const c of sortedClusters) {
    clusterIndex.set(c.id, nodes.length);
    nodes.push({ kind: 'cluster', label: c.label, url: null, deg: 0 });
  }

  const reelIndex = new Map<string, number>();
  for (const r of reelRows) {
    reelIndex.set(r.id, nodes.length);
    nodes.push({
      kind: 'reel',
      label: trim(title(r)),
      url: r.url,
      detailUrl: `/reel/${r.shortcode}`,
      deg: 0,
    });
  }

  const edges: GraphEdge[] = [];
  for (const l of linkRows) {
    const r = reelIndex.get(l.reel_id);
    const c = clusterIndex.get(l.cluster_id);
    // A membership row pointing at a reel or cluster that is not here is not a data error
    // worth failing on — the three selects are not one transaction, so an ingest landing
    // between them can produce exactly this. Drop the edge and carry on.
    if (r === undefined || c === undefined) continue;
    edges.push([r, c]);
    nodes[r].deg++;
    nodes[c].deg++;
  }

  const ledger = sortedClusters
    .map((c) => ({ label: c.label, count: nodes[clusterIndex.get(c.id)!].deg }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));

  const orphans = reelRows.length
    ? [...reelIndex.values()].filter((i) => nodes[i].deg === 0).length
    : 0;

  return {
    nodes,
    edges,
    ledger,
    orphans,
    reelCount: reelRows.length,
    clusterCount: clusterRows.length,
    edgeCount: edges.length,
  };
}

export default function Graph() {
  const { nodes, edges, ledger, orphans, reelCount, clusterCount, edgeCount } = getData();
  // Labels per reel is the number the vault dashboard leads with, for the reason given
  // there: as it approaches 1.00 the taxonomy has fragmented and the graph has become a
  // list with extra steps. The graph is where that is visible rather than merely stated.
  const perReel = reelCount ? edgeCount / reelCount : 0;

  return (
    <main>
      <div className="masthead-block">
        <h1 className="display">
          <Words text="The graph" />
        </h1>
        <Reveal as="p" className="lede" delay={3}>
          Every reel, every label, and which of them share one. Reels never link to each
          other, so any two that connect do so through a label they have in common — which
          is the whole of what this thing claims to know about you.
        </Reveal>
      </div>

      {reelCount === 0 ? (
        <Reveal className="notice">
          <div className="meta" style={{ marginBottom: '0.4rem' }}>
            Nothing ingested yet
          </div>
          There are no reels in this demo snapshot.
        </Reveal>
      ) : (
        <>
          <div className="band">
            <Reveal as="div" className="band-cell" delay={0}>
              <CountUp value={reelCount} />
              <div className="meta">Reels</div>
            </Reveal>
            <Reveal as="div" className="band-cell" delay={1}>
              <CountUp value={clusterCount} />
              <div className="meta">Clusters</div>
            </Reveal>
            <Reveal as="div" className="band-cell" delay={2}>
              {/* Not CountUp: it counts in integers, and the two decimals are the whole
                  signal here — 1.00 and 1.84 are different diagnoses. */}
              <span className="band-figure" data-zero={perReel === 0}>
                {perReel.toFixed(2)}
              </span>
              <div className="meta">Labels per reel</div>
            </Reveal>
            <Reveal
              as="div"
              className="band-cell"
              delay={3}
            >
              <CountUp value={orphans} />
              <div className="meta">Unlabelled</div>
            </Reveal>
          </div>

          <GraphCanvas nodes={nodes} edges={edges} />

          <section className="ledger">
            <div className="ledger-head">
              <div className="meta">
                Clusters by size — the same graph, read as a list, and what this page is
                without JavaScript
              </div>
            </div>
            {ledger.map((c, i) => (
              <Reveal as="div" key={c.label} className="graph-row" delay={i % 6}>
                <div className="graph-row-label">{c.label}</div>
                {/* Width is relative to the largest cluster, not to the corpus: the
                    question this answers is which labels dominate, not what share of
                    everything any one of them holds. */}
                <div
                  className="graph-bar"
                  style={{ width: `${(c.count / Math.max(ledger[0]?.count ?? 1, 1)) * 100}%` }}
                  aria-hidden="true"
                />
                <div className="meta graph-row-count">{c.count}</div>
              </Reveal>
            ))}
            {ledger.length === 0 && (
              <Reveal className="notice">
                <div className="meta" style={{ marginBottom: '0.4rem' }}>
                  No clusters
                </div>
                {reelCount} reel{reelCount === 1 ? '' : 's'} ingested and nothing filed.
                The stored snapshot has no topic connections for these reels.
              </Reveal>
            )}
          </section>
        </>
      )}
    </main>
  );
}
