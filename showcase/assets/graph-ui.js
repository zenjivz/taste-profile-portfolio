const shell = document.querySelector('.graph');
const canvas = shell.querySelector('canvas');
const card = shell.querySelector('.graph-card');
const filter = shell.querySelector('.graph-search');
const buttons = [...shell.querySelectorAll('[data-topic]')];
const { nodes, edges } = JSON.parse(document.querySelector('#graph-data').textContent);
const adjacency = nodes.map(() => []);
for (const [a, b] of edges) {
  adjacency[a].push(b);
  adjacency[b].push(a);
}
const state = { selected: null, query: '', forces: loadForces() };
let graph;

function select(index) {
  state.selected = index;
  const node = index === null ? null : nodes[index];
  for (const button of buttons) {
    button.setAttribute('aria-pressed', String(node?.kind === 'cluster' && button.dataset.topic === node.label));
  }
  card.hidden = !node;
  if (node) {
    const kind = node.kind === 'cluster' ? 'sample Reel' : 'topic';
    card.querySelector('.graph-card-kind').textContent =
      (node.kind === 'cluster' ? 'Topic' : 'Reel') + ' · ' + node.deg + ' ' + kind + (node.deg === 1 ? '' : 's');
    card.querySelector('.graph-card-title').textContent = node.title ?? node.label;
    card.querySelector('.graph-card-links').textContent = node.kind === 'reel'
      ? adjacency[index].map((neighbor) => nodes[neighbor].label).join(' · ')
      : 'Filled dot · shared topic';
    const link = card.querySelector('.graph-card-open');
    link.href = node.url;
    link.textContent = node.kind === 'reel' ? 'View sample Reel' : 'Browse this topic';
  }
  graph?.repaint();
}

graph = createGraph(canvas, nodes, edges, state, adjacency, select);
if (!graph) {
  shell.querySelector('#graph-unavailable').hidden = false;
  canvas.hidden = true;
}

const initialTopic = new URLSearchParams(location.search).get('topic');
const initialNode = nodes.findIndex((node) => node.kind === 'cluster' && node.label === initialTopic);
if (initialNode !== -1) select(initialNode);

for (const button of buttons) {
  button.addEventListener('click', () => {
    const index = nodes.findIndex((node) => node.kind === 'cluster' && node.label === button.dataset.topic);
    if (index !== -1) select(index === state.selected ? null : index);
  });
}
card.querySelector('.graph-card-close').addEventListener('click', () => {
  const previous = state.selected === null ? null : nodes[state.selected];
  select(null);
  (buttons.find((button) => button.dataset.topic === previous?.label) ?? filter).focus();
});
filter.addEventListener('input', () => {
  state.query = filter.value.trim().toLowerCase();
  graph?.repaint();
});
shell.querySelector('[data-fit]').addEventListener('click', () => graph?.fit());
shell.querySelector('[data-layout]').addEventListener('click', () => graph?.reheat());

const forcePanel = shell.querySelector('.graph-forces');
const forceButton = shell.querySelector('[data-forces]');
forceButton.addEventListener('click', () => {
  forcePanel.hidden = !forcePanel.hidden;
  forceButton.setAttribute('aria-expanded', String(!forcePanel.hidden));
});

for (const [key, [min, max, step]] of Object.entries(FORCE_RANGE)) {
  const label = document.createElement('label');
  label.className = 'graph-force';
  const name = document.createElement('span');
  name.className = 'meta';
  name.textContent = FORCE_LABEL[key];
  const input = document.createElement('input');
  input.type = 'range';
  input.name = key;
  input.min = min;
  input.max = max;
  input.step = step;
  input.value = state.forces[key];
  const value = document.createElement('output');
  value.className = 'meta graph-force-value';
  value.value = input.value;
  input.addEventListener('input', () => {
    value.value = input.value;
    state.forces = { ...state.forces, [key]: Number(input.value) };
    try { localStorage.setItem(FORCE_KEY, JSON.stringify(state.forces)); } catch {}
    graph?.reheat(0.45);
  });
  label.append(name, input, value);
  forcePanel.insertBefore(label, forcePanel.lastElementChild);
}

forcePanel.querySelector('button').addEventListener('click', () => {
  state.forces = DEFAULT_FORCES;
  try { localStorage.removeItem(FORCE_KEY); } catch {}
  for (const input of forcePanel.querySelectorAll('input')) {
    input.value = state.forces[input.name];
    input.nextElementSibling.value = input.value;
  }
  graph?.reheat(0.8);
});

const fullButton = shell.querySelector('[data-fullscreen]');
function expand(expanded) {
  shell.classList.toggle('graph-expanded', expanded);
  document.body.classList.toggle('graph-immersive', expanded);
  fullButton.setAttribute('aria-pressed', String(expanded));
  fullButton.textContent = expanded ? 'Exit full screen' : 'Full screen';
}
fullButton.addEventListener('click', () => {
  const expanded = fullButton.getAttribute('aria-pressed') === 'true';
  expand(!expanded);
  if (expanded && document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  if (!expanded) shell.requestFullscreen?.().catch(() => {});
});
document.addEventListener('fullscreenchange', () => {
  if (!document.fullscreenElement) expand(false);
});
window.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !document.fullscreenElement) expand(false);
});
