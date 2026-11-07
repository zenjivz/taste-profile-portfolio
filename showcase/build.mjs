import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, posix, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(fileURLToPath(import.meta.url));
const out = resolve(root, 'dist');
const source = join(root, 'data/showcase.json');
const data = JSON.parse(readFileSync(source, 'utf8'));
const assets = ['base.css', 'showcase.css', 'search.js', 'graph.js', 'graph-ui.js'];
const sourceUrl = 'https://github.com/zenjivz/taste-profile-portfolio';

function assert(valid, message) {
  if (!valid) throw new Error(message);
}

const hasOnly = (object, fields) => Object.keys(object).every((key) => fields.includes(key));
const textField = (value) =>
  typeof value === 'string' && value.trim() === value && value.length > 0 && !/(?:https?:\/\/|@[\w.]+|<|>)/iu.test(value);
assert(data.schemaVersion === 1 && data.dataset === 'synthetic' &&
  hasOnly(data, ['schemaVersion', 'dataset', 'topics', 'reels']), 'Expected a synthetic data manifest.');
assert(Array.isArray(data.topics) && data.topics.length > 0 && data.topics.every(textField) &&
  new Set(data.topics).size === data.topics.length, 'Invalid topic vocabulary.');
assert(Array.isArray(data.reels) && data.reels.length > 0, 'Missing synthetic Reels.');

const seen = new Set();
for (const reel of data.reels) {
  assert(reel && hasOnly(reel, ['id', 'title', 'summary', 'topics', 'takeaway']), 'Unexpected sample field.');
  assert(typeof reel.id === 'string' && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(reel.id) &&
    !seen.has(reel.id), 'Invalid or duplicate sample identifier.');
  assert(textField(reel.title) && textField(reel.summary) &&
    (reel.takeaway === undefined || textField(reel.takeaway)), 'Invalid synthetic copy.');
  assert(Array.isArray(reel.topics) && reel.topics.length > 0 && new Set(reel.topics).size === reel.topics.length &&
    reel.topics.every((topic) => data.topics.includes(topic)), 'Invalid sample topic assignment.');
  seen.add(reel.id);
}
assert(data.topics.every((topic) => data.reels.some((reel) => reel.topics.includes(topic))), 'An unused topic is in the manifest.');
assert(seen.has('paper-diffuser'), 'The case-study example is missing.');

const esc = (value) => String(value).replace(/[&<>"']/g, (char) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]
);
const inlineJson = (value) => JSON.stringify(value).replace(/[<>&]/g, (char) =>
  '\\u' + char.codePointAt(0).toString(16).padStart(4, '0')
);
const reelUrl = (id) => '/reel/' + id + '/';
const topicUrl = (topic) => '/search/?topic=' + encodeURIComponent(topic);
function staticUrl(file, url) {
  const [path, query] = url.slice(1).split('?');
  const target = !path || path.endsWith('/') ? path + 'index.html' : path;
  return posix.relative(posix.dirname(file), target) + (query ? '?' + query : '');
}
const sample = '<span class="sample-badge meta">Sample data</span>';
const fixture = data.reels.find((reel) => reel.id === 'paper-diffuser');
const topics = [...data.topics].sort((a, b) => a.localeCompare(b, 'en'));

function page(title, current, content, script = '') {
  const nav = [['/', 'Case study', 'case'], ['/search/', 'Search', 'search'], ['/graph/', 'Topic graph', 'graph']]
    .map(([url, label, id]) => `<a href="${url}"${current === id ? ' aria-current="page"' : ''}>${label}</a>`).join('');
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="description" content="A case study and interactive sample of Taste Profile.">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'none'; img-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'">
  <title>${esc(title)} | Taste Profile</title>
  <link rel="icon" href="/assets/icon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/assets/base.css">
  <link rel="stylesheet" href="/assets/showcase.css">
</head>
<body>
  <div class="shell">
    <header class="masthead">
      <a href="/" class="wordmark">Taste Profile</a>
      <nav class="nav meta" aria-label="Main navigation">${nav}</nav>
    </header>
    ${content}
    <footer class="footer">Taste Profile showcase · Fictional examples written for this demo.</footer>
  </div>
  ${script === 'graph-ui.js' ? '<script defer src="/assets/graph.js"></script>' : ''}
  ${script ? `<script defer src="/assets/${script}"></script>` : ''}
</body>
</html>
`;
}

function chips(labels) {
  return '<div class="chips" aria-label="Topics">' + labels.map((label) =>
    `<a class="chip" href="${topicUrl(label)}">${esc(label)}</a>`).join('') + '</div>';
}

function hit(reel, search = false) {
  return `<article class="hit"${search ? ` data-reel="${reel.id}" data-topics="${esc(JSON.stringify(reel.topics))}"` : ''}>
    <p class="meta">${reel.topics.map(esc).join(' · ')}</p>
    <a class="hit-title" href="${reelUrl(reel.id)}">${esc(reel.title)}</a>
    <p class="hit-snippet">${esc(reel.summary)}</p>
  </article>`;
}

function home() {
  return page('Case study', 'case', `
    <main>
      <div class="case-hero">
        <div>
          ${sample}
          <h1 class="display">Find the idea you saved.</h1>
          <p class="lede">Taste Profile turns saved Instagram Reels into a personal library you can search and browse by topic.</p>
          <div class="actions">
            <a class="action primary" href="/graph/">Explore the topic graph</a>
            <a class="action" href="/search/">Search sample Reels</a>
          </div>
        </div>
        <aside class="case-index" aria-labelledby="try-it">
          <p class="meta">A short walkthrough</p>
          <h2 id="try-it">One Reel, two ways to find it</h2>
          <a href="/search/?q=paper%20diffuser">Search “paper diffuser” <span>01</span></a>
          <a href="/graph/?topic=Lighting">Browse Lighting <span>02</span></a>
          <a href="${reelUrl(fixture.id)}">Open the sample Reel <span>03</span></a>
        </aside>
      </div>
      <div class="case-sections">
        <section><p class="meta">01 · Problem</p><h2>Saving is easy. Finding is harder.</h2><p>I often remember an idea long after I’ve forgotten the creator or caption. I wanted a way to find it from the clue I still had.</p></section>
        <section><p class="meta">02 · Product decision</p><h2>Give one Reel more than one way in.</h2><p>Search starts with a remembered detail. The topic graph starts with an interest. A Reel can belong to both its subject and the technique that made it worth saving.</p></section>
        <section><p class="meta">03 · Implementation</p><h2>Separate processing from browsing.</h2><p>The personal workflow uses a Python worker to suggest topics, normalize labels, and write linked Obsidian notes. Supabase queues that work while the Next.js app on Vercel handles browsing. This showcase runs on fictional examples.</p><p><a href="${sourceUrl}" rel="noreferrer">View source on GitHub</a></p></section>
      </div>
    </main>`);
}

function searchPage() {
  return page('Search', 'search', `
    <main>
      <div class="masthead-block">
        <p class="meta">Browse the library</p>
        <h1 class="display">Search</h1>
        <p class="lede">Start with a phrase you remember, or use a topic to narrow the sample collection.</p>
      </div>
      <p class="browse-label">${sample}</p>
      <form class="searchbar" action="/search/" method="get" role="search">
        <input type="search" name="q" aria-label="Search sample Reels" placeholder="Try paper diffuser">
        <button type="submit">Search</button>
      </form>
      ${chips(topics)}
      <p class="search-status meta" id="search-status" role="status">${data.reels.length} sample Reels</p>
      <noscript><p class="sample-note">Enable JavaScript to filter the sample collection. All items are listed below.</p></noscript>
      <p id="no-results" hidden>No sample Reels matched. Try a different phrase or <a href="/search/">see all samples</a>.</p>
      <div id="search-results">${data.reels.map((reel) => hit(reel, true)).join('')}</div>
    </main>`, 'search.js');
}

function graphPage() {
  const nodes = topics.map((topic) => ({ kind: 'cluster', label: topic, url: topicUrl(topic), deg: 0 }));
  const edges = [];
  for (const reel of data.reels) {
    const index = nodes.length;
    nodes.push({ kind: 'reel', label: reel.title, url: reelUrl(reel.id), deg: reel.topics.length });
    for (const topic of reel.topics) {
      const cluster = topics.indexOf(topic);
      nodes[cluster].deg++;
      edges.push([index, cluster]);
    }
  }
  return page('Topic graph', 'graph', `
    <main>
      <div class="masthead-block">
        <p class="meta">Browse the library</p>
        <h1 class="display">The topic graph</h1>
        <p class="lede">${data.reels.length} sample Reels across ${topics.length} topics. Select a topic to see what it connects.</p>
      </div>
      <p class="browse-label">${sample}</p>
      <section class="graph" aria-label="Interactive topic graph">
        <div class="graph-controls">
          <input class="graph-search" type="search" aria-label="Filter the graph" placeholder="Filter by title or topic">
          <button type="button" class="graph-button meta" data-fit>Fit</button>
          <button type="button" class="graph-button meta" data-layout>Re-lay out</button>
          <button type="button" class="graph-button meta" data-forces aria-expanded="false" aria-controls="graph-forces">Forces</button>
          <button type="button" class="graph-button meta" data-fullscreen aria-pressed="false">Full screen</button>
        </div>
        <div class="graph-forces" id="graph-forces" hidden><button type="button" class="graph-force-reset meta">Reset to defaults</button></div>
        <div class="graph-stage">
          <canvas class="graph-canvas" aria-label="Map of sample Reels and their topics"></canvas>
          <aside class="graph-card" hidden>
            <div class="meta graph-card-kind"></div>
            <div class="graph-card-title"></div>
            <div class="meta graph-card-links"></div>
            <a class="graph-card-open" href="/search/">Open selection</a>
            <button class="graph-card-close" type="button" aria-label="Clear selection">Close</button>
          </aside>
        </div>
        <p class="graph-legend">Filled dots are topics. Hollow dots are Reels. Drag to pan, scroll or pinch to zoom, and select a dot to inspect it.</p>
        <p class="sample-note" id="graph-unavailable" hidden>The canvas is unavailable. Browse the topics below.</p>
        <div class="graph-topics" aria-label="Select a topic">${topics.map((topic) =>
          `<button type="button" data-topic="${esc(topic)}" aria-pressed="false">${esc(topic)}</button>`).join('')}</div>
      </section>
      <details class="graph-readout">
        <summary>Browse the graph as a list</summary>
        <ul>${nodes.filter((node) => node.kind === 'cluster').map((node) =>
          `<li><a href="${node.url}">${esc(node.label)}</a> <span class="meta">${node.deg} sample Reels</span></li>`).join('')}</ul>
      </details>
      <script type="application/json" id="graph-data">${inlineJson({
        nodes: nodes.map((node) => ({ ...node, url: staticUrl('graph/index.html', node.url) })), edges,
      })}</script>
    </main>`, 'graph-ui.js');
}

function field(label, value) {
  return `<div class="detail-field"><div class="meta detail-label">${esc(label)}</div><div class="detail-value">${esc(value)}</div></div>`;
}

function reelPage(reel) {
  const related = data.reels.filter((other) => other.id !== reel.id).map((other) => ({
    other, overlap: other.topics.filter((topic) => reel.topics.includes(topic)).length,
  })).filter(({ overlap }) => overlap > 0).sort((a, b) => b.overlap - a.overlap).slice(0, 3);
  return page(reel.title, 'detail', `
    <main class="showcase-reel">
      <p class="reel-back"><a href="/search/">All sample Reels</a></p>
      <div class="masthead-block">
        <p class="meta">${sample}</p>
        <h1 class="display is-long">${esc(reel.title)}</h1>
      </div>
      ${chips(reel.topics)}
      <div class="detail">
        ${field('Summary', reel.summary)}
        ${reel.takeaway ? field('What it illustrates', reel.takeaway) : ''}
        ${field('Source', 'Fictional example created for this showcase.')}
      </div>
      <section class="related" aria-labelledby="related">
        <h2 class="display" id="related">Related Reels</h2>
        <p class="sample-note">Sample items that share one or more topics.</p>
        ${related.length ? related.map(({ other }) => hit(other)).join('') : '<p class="sample-note">No other samples share these topics yet.</p>'}
      </section>
    </main>`);
}

const pages = new Map([
  ['index.html', home()],
  ['search/index.html', searchPage()],
  ['graph/index.html', graphPage()],
  ...data.reels.map((reel) => ['reel/' + reel.id + '/index.html', reelPage(reel)]),
]);
const icon = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="8" fill="#f1efe4"/><path d="M11 23h13m0 0 12-10M24 23l11 13" stroke="#40573c" stroke-width="2" fill="none"/><circle cx="24" cy="23" r="5" fill="#40573c"/><g fill="#f1efe4" stroke="#40573c" stroke-width="2"><circle cx="10" cy="23" r="3"/><circle cx="36" cy="13" r="3"/><circle cx="36" cy="37" r="3"/></g></svg>';
const publicFiles = new Set([...pages.keys(), ...assets.map((name) => 'assets/' + name), 'assets/icon.svg']);
for (const [file, html] of pages) {
  for (const [, attribute, url] of html.matchAll(/(href|src|action)="([^"]+)"/g)) {
    if (file === 'index.html' && attribute === 'href' && url === sourceUrl) continue;
    assert(url.startsWith('/') && !url.startsWith('//'), 'External target in ' + file + ': ' + url);
    const pathname = url.slice(1).split('?')[0];
    assert(publicFiles.has(!pathname || pathname.endsWith('/') ? pathname + 'index.html' : pathname),
      'Broken internal target in ' + file + ': ' + url);
  }
}

if (!process.argv.includes('--check')) {
  assert(dirname(out) === root && basename(out) === 'dist', 'Unsafe output path.');
  rmSync(out, { recursive: true, force: true });
  for (const [name, html] of pages) {
    const file = join(out, name);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, html.replace(/(href|src|action)="([^"]+)"/g, (match, attribute, url) =>
      url === sourceUrl ? match : attribute + '="' + staticUrl(name, url) + '"'));
  }
  mkdirSync(join(out, 'assets'));
  for (const name of assets) copyFileSync(join(root, 'assets', name), join(out, 'assets', name));
  writeFileSync(join(out, 'assets/icon.svg'), icon);
}
console.log(`Validated ${data.reels.length} synthetic Reels, ${data.topics.length} topics, and ${pages.size} static pages.`);
