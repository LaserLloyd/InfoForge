// InfoForge reader. Search results and the written answer load side by side, so the
// passages are there to read while the model works, and stay when it cannot.
'use strict';
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
};
const box = $('answer'), passages = $('passages'), list = $('list'), input = $('q');
let running = null;

const say = text => { $('live').textContent = text; };
const month = day => {
  const [y, m] = (day || '').split('-').map(Number);
  return y && m ? new Date(y, m - 1, 1).toLocaleDateString('en', { month: 'long', year: 'numeric' }) : 'unknown date';
};

async function getJSON(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  data.status = response.status;
  return data;
}

function showBox(kind, title, ...kids) {
  box.dataset.kind = kind;
  box.replaceChildren(el('h2', { textContent: title }), ...kids);
  box.hidden = false;
}

// Bold the question's own words. Text nodes only: nothing from an article is ever markup here.
function passage(text, question) {
  const words = (question.toLowerCase().match(/[\p{L}\p{N}]{4,}/gu) || [])
    .filter(w => !/^(what|when|where|which|does|have|that|this|with|from|were|many|much|long|about)$/.test(w))
    .map(w => w.replace(/(ing|ed|es|s)$/, '')).filter(w => w.length > 2);
  const p = el('p', { className: 'passage' });
  if (!words.length) { p.textContent = text; return p; }
  const pattern = new RegExp(`(?<![\\p{L}\\p{N}])(${words.join('|')})[\\p{L}\\p{N}]*`, 'giu');
  let last = 0;
  for (const hit of text.matchAll(pattern)) {
    p.append(text.slice(last, hit.index), el('mark', { textContent: hit[0] }));
    last = hit.index + hit[0].length;
  }
  p.append(text.slice(last));
  return p;
}

function showSources(data, question) {
  list.replaceChildren(...data.sources.map(s => el('li', {},
    s.read ? el('a', { href: s.read, textContent: s.title }) : el('strong', { textContent: s.title }),
    passage(s.excerpt || '', question))));
  $('credit').textContent = data.attribution || '';
  passages.hidden = !data.sources.length;
}

function showNothing(error, question) {
  passages.hidden = true;
  if (error.code === 'no_sources') {
    showBox('none', 'Nothing found',
      el('p', { className: 'answer__text', textContent: 'The library has no article on this.' }),
      el('p', { className: 'answer__note', textContent: 'Try a name or fewer words.' }));
    say('Nothing found.');
  } else {
    showBox('fault', 'The library could not be searched',
      el('p', { className: 'answer__text', textContent: 'This is a fault, not an answer: it says nothing about whether the library covers your question.' }),
      el('p', { className: 'answer__note', textContent: error.message }));
    say('The library could not be searched.');
  }
}

const NO_MODEL = 'The passages below are quoted straight from the articles.';
function showAnswer(data) {
  const text = body => el('p', { className: 'answer__text', textContent: body });
  const note = body => el('p', { className: 'answer__note', textContent: body });
  if (data.reason === 'answered') {
    const kids = [text(data.answer)];
    const cited = data.sources.filter(s => data.cited.includes(s.title));
    const from = el('p', { className: 'answer__from' }, 'From ');
    cited.forEach((s, i) => from.append(i ? ', ' : '', el('a', { href: s.read || s.url, textContent: s.title })));
    if (cited.length) kids.push(from);
    for (const problem of data.citation_problems || []) {
      kids.push(el('div', { className: 'ui-callout ui-callout--warning' }, `Check before you rely on it: the answer ${problem}.`));
    }
    if (data.answer_truncated) {
      kids.push(el('div', { className: 'ui-callout ui-callout--warning' }, 'The answer was cut off and may be incomplete.'));
    }
    if (data.unsupported_numbers.length) {
      kids.push(el('div', { className: 'ui-callout ui-callout--warning' },
        `Check before you rely on it: ${data.unsupported_numbers.join(', ')} does not appear in the articles that were read.`));
    }
    showBox('answer', 'Answer', ...kids);
    say('Answer ready.');
  } else if (data.reason === 'not_in_sources') {
    showBox('none', 'Not in the articles', text('The articles found do not answer this.'), note(data.answer || ''));
    say('The articles do not answer this.');
  } else if (data.reason === 'uncited') {
    showBox('none', 'No answer', text('The model named no article for what it wrote, so it is not shown.'), note(NO_MODEL));
    say('No answer that names its source.');
  } else if (data.status === 429) {
    showBox('none', 'No written answer', text('Two answers are already being written. Ask again in a moment.'), note(NO_MODEL));
    say('Busy.');
  } else if (['key_missing', 'key_rejected'].includes(data.error?.code)) {
    showBox('fault', 'No written answer', text(data.error.code === 'key_missing'
      ? 'The answering model needs a key and none is set.' : 'The answering model refused the key.'),
      note(`${data.error.fix.replaceAll("`", "")} ${NO_MODEL}`));
    say('No written answer.');
  } else if (['llm_unreachable', 'llm_rejected'].includes(data.error?.code)) {
    showBox('none', 'No written answer', text('The answering model is not available right now.'), note(NO_MODEL));
    say('No written answer. Passages from the articles are listed.');
  } else {
    showNothing(data.error || { code: '', message: 'No reply.' });
  }
}

async function run(question) {
  running?.abort();
  const { signal } = running = new AbortController();
  document.body.classList.add('has-results');
  document.title = `${question} · InfoForge`;
  const write = $('write').checked;
  box.hidden = !write;
  passages.hidden = true;
  if (write) {
    showBox('wait', 'Reading the articles', el('div', { className: 'wait' },
      ...['92%', '100%', '64%'].map(w => { const s = el('span', { className: 'ui-skeleton' }); s.style.width = w; return s; })));
  }
  say('Searching.');
  const offline = { sources: [], error: { code: 'offline', message: 'InfoForge is not answering. Is it running?' } };
  const guard = promise => promise.catch(e => { if (e.name === 'AbortError') throw e; return offline; });
  try {
    const answer = write ? guard(getJSON('/api/ask', {
      method: 'POST', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }),
    })) : null;
    answer?.catch(() => {});
    const found = await guard(getJSON(`/api/search?q=${encodeURIComponent(question)}`, { signal }));
    if (signal.aborted) return;
    if (found.error) { showNothing(found.error); return; }
    showSources(found, question);
    if (!write) { say(`${found.sources.length} articles found.`); return; }
    const data = await answer;
    if (!signal.aborted) showAnswer(data);
  } catch (e) {
    if (e.name !== 'AbortError') throw e;
  }
}

function fromAddress() {
  const question = (new URLSearchParams(location.search).get('q') || '').trim();
  input.value = question;
  if (question) { run(question); return; }
  running?.abort();
  document.body.classList.remove('has-results');
  document.title = 'InfoForge';
  box.hidden = passages.hidden = true;
  input.focus({ preventScroll: true });
}

$('form').addEventListener('submit', event => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  const address = `/?q=${encodeURIComponent(question)}`;
  if (location.pathname + location.search !== address) history.pushState(null, '', address);
  input.blur();
  run(question);
});
addEventListener('popstate', fromAddress);

try { $('write').checked = localStorage.getItem('infoforge.write') !== 'no'; } catch { /* private mode */ }
$('write').addEventListener('change', () => {
  try { localStorage.setItem('infoforge.write', $('write').checked ? 'yes' : 'no'); } catch { /* private mode */ }
});

// ---- status
const row = (name, lines, bad) => el('div', {}, el('dt', { textContent: name }),
  ...lines.filter(Boolean).map(t => el('dd', { textContent: t, className: bad ? 'bad' : '' })));
const KEY_STATE = { present: 'Key set', missing: 'No key set', rejected: 'Key refused', unreachable: 'Not reachable' };
const when = seconds => seconds ? `Last worked ${new Date(seconds * 1000).toLocaleString()}` : '';

async function loadStatus() {
  const data = await getJSON('/api/status');
  $('status-body').replaceChildren(el('dl', { className: 'rows' },
    ...(data.archives.length ? data.archives.map(a => row(a.name, [`${a.articles.toLocaleString('en')} pages, copied ${month(a.date)}`]))
      : [row('Library', ['Not answering'], true)]),
    ...data.keys.map(k => row(k.name === 'llm' ? 'Answering model' : `Answering model (${k.name})`,
      [KEY_STATE[k.state], when(k.last_worked), `Set in ${k.where}`], k.state === 'rejected'))));
  const first = data.archives[0];
  $('archive').textContent = first ? `${first.name}, ${month(first.date)}` : 'Library not answering';
}
$('open-status').addEventListener('click', () => { $('status').showModal(); loadStatus().catch(() => {}); });
$('check').addEventListener('click', async () => {
  const button = $('check');
  button.disabled = true;
  button.textContent = 'Checking';
  try {
    const data = await getJSON('/api/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    $('status-body').replaceChildren(el('dl', { className: 'rows' },
      row('Library', data.library.ok ? ['Articles open and the search finds them', ...data.library.warnings] : data.library.problems, !data.library.ok),
      ...data.model.map(m => row(m.name === 'llm' ? 'Answering model' : `Answering model (${m.name})`, [m.message], !m.ok))));
  } catch {
    $('status-body').replaceChildren(el('p', { textContent: 'InfoForge is not answering.' }));
  }
  button.disabled = false;
  button.textContent = 'Check again';
});

fromAddress();
loadStatus().catch(() => { $('archive').textContent = 'Library not answering'; });
