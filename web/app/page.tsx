import Link from 'next/link';
import samples from '../../fixtures/reels.sample.json';
import { GraphCanvas, type GraphEdge, type GraphNode } from './graph/canvas';

const counts = new Map<string, number>();
for (const entry of samples) {
  for (const topic of entry.topics) counts.set(topic, (counts.get(topic) ?? 0) + 1);
}
const clusterPositions = new Map<string, number>();
const nodes: GraphNode[] = samples.map((entry) => ({
  kind: 'reel', label: entry.title, url: '#'+entry.id, deg: entry.topics.length,
}));
for (const [topic, deg] of counts) {
  clusterPositions.set(topic, nodes.length);
  nodes.push({ kind: 'cluster', label: topic, url: null, deg });
}
const edges: GraphEdge[] = samples.flatMap((entry, index) =>
  entry.topics.map((topic): GraphEdge => [index, clusterPositions.get(topic)!]),
);

export default function SampleGraph() {
  return (
    <main>
      <div className="masthead-block">
        <div className="meta">Source preview / fictional data</div>
        <h1 className="display">Taste Profile</h1>
        <p className="lede">Open the graph or read the sample records below.</p>
      </div>
      <GraphCanvas nodes={nodes} edges={edges} />
      <section className="ledger" aria-labelledby="sample-records">
        <div className="ledger-head"><h2 id="sample-records" className="meta">Sample records</h2></div>
        {samples.map((entry) => (
          <article key={entry.id} id={entry.id} className="notice">
            <h3 className="display"><Link href={'#'+entry.id}>{entry.title}</Link></h3>
            <p>{entry.summary}</p>
            <p className="meta">{entry.topics.join(' / ')}</p>
          </article>
        ))}
      </section>
    </main>
  );
}
