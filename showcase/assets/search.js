const form = document.querySelector('.searchbar');
const input = form.elements.q;
const status = document.querySelector('#search-status');
const empty = document.querySelector('#no-results');
const list = document.querySelector('#search-results');
const cards = [...list.querySelectorAll('[data-reel]')];

function normalize(text) {
  return text.normalize('NFKD').toLocaleLowerCase('en').replace(/\p{M}/gu, '');
}

function showResults() {
  const params = new URLSearchParams(location.search);
  const query = params.get('q')?.trim() ?? '';
  const topic = params.get('topic') ?? '';
  input.value = query;
  const terms = normalize(query).split(/\s+/u).filter(Boolean);

  const ranked = cards.map((card, index) => {
    const topics = JSON.parse(card.dataset.topics);
    const title = normalize(card.querySelector('.hit-title').textContent);
    const summary = normalize(card.querySelector('.hit-snippet').textContent);
    const labels = normalize(topics.join(' '));
    const scores = terms.map((term) =>
      (title.includes(term) ? 4 : 0) + (labels.includes(term) ? 3 : 0) + (summary.includes(term) ? 1 : 0)
    );
    const matches = (!topic || topics.includes(topic)) && scores.every((score) => score > 0);
    return { card, index, matches, score: scores.reduce((sum, score) => sum + score, 0) };
  });
  ranked.sort((a, b) => b.score - a.score || a.index - b.index);

  for (const { card, matches } of ranked) {
    card.hidden = !matches;
    list.append(card);
  }
  const count = ranked.filter(({ matches }) => matches).length;
  status.textContent = count + (count === 1 ? ' sample Reel' : ' sample Reels') + (topic ? ' in ' + topic : '');
  empty.hidden = count !== 0;
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  const params = new URLSearchParams();
  if (input.value.trim()) params.set('q', input.value.trim());
  const url = new URL(location.href);
  url.search = params;
  if (location.protocol === 'file:') {
    location.assign(url.href);
    return;
  }
  history.pushState(null, '', url.href);
  showResults();
});
window.addEventListener('popstate', showResults);
showResults();
