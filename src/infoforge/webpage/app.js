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
const OFFLINE = { sources: [], error: { code: 'offline', message: 'InfoForge is not answering. Is it still running?', fix: '' } };
let running = null;     // the AbortController of the answer being written, if there is one
let shown = null;       // that question: { question, found, answer }

const halt = () => { running?.abort(); running = null; };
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
  clearInterval(box.clock);
  const held = box.contains(document.activeElement), head = el('h2', { textContent: title, tabIndex: -1 });
  box.dataset.kind = kind;
  box.replaceChildren(head, ...kids);
  box.hidden = false;
  if (held) (box.querySelector('button') || head).focus({ preventScroll: true });     // the button that was pressed is gone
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

// The question goes along, so that the article's bar can lead back to these results.
const readLink = s => `${s.read}?q=${encodeURIComponent(shown.question)}`;

function showSources(data, question) {
  const several = new Set(data.sources.map(s => s.archive)).size > 1;
  list.replaceChildren(...data.sources.map(s => el('li', {},
    s.read ? el('a', { href: readLink(s), textContent: s.title }) : el('strong', { textContent: s.title }),
    several ? el('p', { className: 'fine', textContent: `${s.archive}, ${month(s.archive_date)}` }) : '',
    passage(s.excerpt || '', question))));
  $('credit').textContent = data.attribution || '';
  passages.hidden = !data.sources.length;
}

const text = (...body) => el('p', { className: 'answer__text' }, ...body);
const note = body => el('p', { className: 'answer__note', textContent: body });
const warning = body => el('div', { className: 'ui-callout ui-callout--warning', textContent: body });
const actions = (...buttons) => el('div', { className: 'answer__do' }, ...buttons.filter(Boolean));
const button = (label, onclick, look = '') => el('button', { type: 'button', className: `ui-btn ${look}`.trim(), textContent: label, onclick });
const plain = words => (words || '').replaceAll('`', '');
const again = () => button('Try again', () => write());

function showNothing(error, question) {
  passages.hidden = true;
  if (error.code === 'no_sources') {
    showBox('none', 'Nothing found', text('The library has no article on this.'),
      note('Try the name of the thing, or fewer words.'),
      actions(button('Change the question', () => { input.focus(); input.select(); })));
    say('Nothing found.');
  } else {
    const [what, fix] = [plain(error.message), plain(error.fix)];
    const reported = fix && !what.includes(fix.slice(0, 25)) ? `${what}\n\n${fix}` : what;
    showBox('fault', 'The library could not be searched',
      text('This is a fault, not an answer: it says nothing about whether the library covers your question.'),
      actions(button('Try again', () => run(question)), button('See what is wrong', openSettings, 'ui-btn--ghost')),
      el('details', {}, el('summary', { textContent: 'What InfoForge reported' }),
        el('pre', { textContent: reported })));
    say('The library could not be searched.');
  }
}

// "[Sourdough]" in the answer opens that article. A title that was not read stays text.
function withLinks(answer, sources, linked) {
  const parts = [];
  let last = 0;
  for (const hit of answer.matchAll(/\[([^[\]]+)\]/g)) {
    const source = sources.find(s => s.title.toLowerCase() === hit[1].trim().toLowerCase());
    if (!source?.read) continue;
    parts.push(answer.slice(last, hit.index + 1), el('a', { href: readLink(source), textContent: hit[1] }));
    linked.add(source.title);
    last = hit.index + hit[0].length - 1;         // the brackets stay
  }
  return [...parts, answer.slice(last)];
}

function copyButton(data) {
  if (!navigator.clipboard) return null;      // no secure page: the text can still be selected
  const copy = button('Copy answer', async () => {
    const from = data.sources.filter(s => data.cited.includes(s.title)).map(s => `${s.title} (${s.archive}, ${month(s.archive_date)})`);
    try {
      await navigator.clipboard.writeText(`${data.answer}\n\nFrom: ${from.join('; ')}`);
      copy.textContent = 'Copied';
      say('Copied.');
    } catch { copy.textContent = 'Could not copy'; }
    setTimeout(() => { copy.textContent = 'Copy answer'; }, 2000);
  });
  return copy;
}

const NO_MODEL = 'The passages below are quoted straight from the articles.';
function showAnswer(data) {
  if (data.reason === 'answered') {
    const linked = new Set();
    const kids = [text(...withLinks(data.answer, data.sources, linked))];
    const cited = data.sources.filter(s => data.cited.includes(s.title) && !linked.has(s.title));
    const from = el('p', { className: 'answer__from' }, linked.size ? 'Also from ' : 'From ');
    cited.forEach((s, i) => from.append(i ? ', ' : '', el('a', { href: s.read ? readLink(s) : s.url, textContent: s.title })));
    if (cited.length) kids.push(from);
    for (const problem of data.citation_problems || []) {
      kids.push(warning(`Check before you rely on it: the answer ${problem}.`));
    }
    if (data.answer_truncated) kids.push(warning('The answer was cut off and may be incomplete.'));
    if (data.unsupported_numbers.length) {
      kids.push(warning(`Check before you rely on it: ${data.unsupported_numbers.join(', ')} does not appear in the articles that were read.`));
    }
    kids.push(actions(copyButton(data), data.answer_truncated ? again() : null));
    showBox('answer', 'Answer', ...kids);
    say('Answer ready.');
  } else if (data.reason === 'not_in_sources') {
    showBox('none', 'Not in the articles', text('The articles found do not answer this.'), note(data.answer || ''));
    say('The articles do not answer this.');
  } else if (data.reason === 'uncited') {
    showBox('none', 'No answer', text('The model named no article for what it wrote, so it is not shown.'), note(NO_MODEL), actions(again()));
    say('No answer that names its source.');
  } else if (data.reason === 'stopped') {
    showBox('none', 'No written answer', text('You stopped it before it was ready.'), note(NO_MODEL), actions(button('Write the answer', () => write())));
    say('Stopped.');
  } else if (data.status === 429) {
    showBox('none', 'No written answer', text('Two answers are already being written. Try again in a moment.'), note(NO_MODEL), actions(again()));
    say('Busy.');
  } else if (['key_missing', 'key_rejected'].includes(data.error?.code)) {
    showBox('fault', 'No written answer', text(data.error.code === 'key_missing'
      ? 'The answering model needs a key and none is set.' : 'The answering model refused the key.'),
      note(NO_MODEL), note(`To fix it on the computer that runs InfoForge: ${plain(data.error.fix)}`), actions(again()));
    say('No written answer.');
  } else if (['llm_unreachable', 'llm_rejected'].includes(data.error?.code)) {
    showBox('none', 'No written answer', text('The answering model is not available right now.'), note(NO_MODEL), actions(again()));
    say('No written answer. Passages from the articles are listed.');
  } else {
    showNothing(data.error || { code: '', message: 'No reply.' }, shown.question);
  }
}

function showWaiting(start, stop) {
  const bars = el('div', { className: 'wait' }, ...['92%', '100%', '64%'].map(w => {
    const s = el('span', { className: 'ui-skeleton' }); s.style.width = w; return s; }));
  const line = note('');
  line.hidden = true;
  showBox('wait', 'Reading the articles', bars, line, actions(button('Stop', stop)));
  box.clock = setInterval(() => {
    const seconds = Math.round((Date.now() - start) / 1000);
    line.hidden = seconds < 5;
    line.textContent = `${box.queued ? 'Waiting for an earlier answer to finish' : 'Writing the answer'}, ${seconds} seconds so far.${passages.hidden ? '' : ' The passages below are ready to read.'}`;
  }, 1000);
}

// ---- results of this tab, so that Back from an article shows them at once
// and does not ask the model a second time. Gone when the tab is closed.
const KEPT = 'infoforge.results';
const listOf = (rows, fits) => Array.isArray(rows) && rows.every(fits);
const isText = value => typeof value === 'string';
const isSource = s => isText(s?.title) && [s.excerpt, s.archive_date].every(v => v == null || isText(v));
/** Is this what keep() writes? Another version of the page may have left something else. */
const isKept = k => isText(k?.question) && listOf(k.found?.sources, isSource) && (!k.answer || (isText(k.answer.reason)
  && listOf(k.answer.sources, isSource) && [k.answer.cited, k.answer.unsupported_numbers, k.answer.citation_problems || []].every(v => listOf(v, isText))
  && (isText(k.answer.answer) || k.answer.reason === 'uncited')));
function kept() {
  try {
    const rows = JSON.parse(sessionStorage.getItem(KEPT));
    return Array.isArray(rows) ? rows.filter(isKept) : [];
  } catch { return []; }
}
function keep() {
  if (!shown.found?.sources.length) return;
  const { question, found, answer } = shown;
  const lasting = ['answered', 'not_in_sources', 'uncited'].includes(answer?.reason) ? answer : null;
  const rest = kept().filter(k => k.question !== question).slice(-7);
  try { sessionStorage.setItem(KEPT, JSON.stringify([...rest, { question, found, answer: lasting }])); } catch { /* full or private mode */ }
}

const guard = promise => promise.catch(e => { if (e.name === 'AbortError') throw e; return OFFLINE; });

/** Ask for the written answer to the question on screen, and show it. */
async function write() {
  halt();
  const mine = running = new AbortController(), here = shown, start = Date.now();
  here.answer = null;
  here.wait = () => showWaiting(start, () => { halt(); here.answer = { reason: 'stopped' }; showAnswer(here.answer); });
  box.queued = false;
  here.wait();
  try {
    const send = () => guard(getJSON('/api/ask', {
      method: 'POST', signal: mine.signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: here.question }),
    }));
    let data = await send();
    // The server writes two answers at once, and one that was stopped here runs on there: wait for a place.
    for (let tries = 0; data.status === 429 && tries < 20; tries++) {
      box.queued = true;
      await new Promise(done => setTimeout(done, 3000));
      if (mine.signal.aborted) return;
      data = await send();
    }
    await here.search;                      // the passages come first
    if (mine.signal.aborted) return;        // stopped, or a search that failed has the say
    here.answer = data;
    running = null;
    if (wanted()) showAnswer(data);         // switched off meanwhile: it is there when it is switched on again
    keep();
  } catch (e) { if (e.name !== 'AbortError') throw e; }
}

async function search(here) {
  const found = await guard(getJSON(`/api/search?q=${encodeURIComponent(here.question)}`));
  if (shown !== here) return;
  here.found = found;
  if (found.error) { halt(); showNothing(found.error, here.question); return; }
  showSources(found, here.question);
  keep();
  if (!wanted()) say(`${found.sources.length} articles found.`);
}

/** Show a question from the start: the passages and, beside them, the written answer.
    `before` is what this tab already has of it. */
function run(question, before) {
  halt();
  clearInterval(box.clock);
  document.body.classList.add('has-results');
  document.title = `${question} · InfoForge`;
  $('library-down').hidden = box.hidden = passages.hidden = true;
  const here = shown = { question, found: null, answer: null, ...before };
  if (before) showSources(here.found, question);
  if (wanted()) { if (here.answer) showAnswer(here.answer); else write(); }
  if (!before) { say('Searching.'); here.search = search(here); }
}

function fromAddress() {
  const question = (new URLSearchParams(location.search).get('q') || '').trim();
  input.value = question;
  if (question) { run(question, reloaded ? undefined : kept().find(k => k.question === question)); return; }
  halt();
  clearInterval(box.clock);
  shown = null;
  document.body.classList.remove('has-results');
  document.title = 'InfoForge';
  box.hidden = passages.hidden = true;
  input.focus({ preventScroll: true });
}
let reloaded = performance.getEntriesByType('navigation')[0]?.type === 'reload';    // then ask afresh

$('form').addEventListener('submit', event => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  const address = `/?q=${encodeURIComponent(question)}`;
  if (location.pathname + location.search !== address) history.pushState(null, '', address);
  if (matchMedia('(pointer: coarse)').matches) input.blur();      // puts the phone's keyboard away
  if (shown?.question === question && (running || !shown.found)) return;      // Enter pressed twice or held: it is on its way
  run(question);
});
$('new').addEventListener('click', event => {
  event.preventDefault();
  history.pushState(null, '', '/');
  fromAddress();
  loadStatus().catch(() => {});
});
addEventListener('popstate', () => { reloaded = false; fromAddress(); });

// ---- settings
const switches = document.querySelectorAll('[data-write]');
const wanted = () => switches[0].checked;
const setWrite = on => switches.forEach(s => { s.checked = on; });
try { setWrite(localStorage.getItem('infoforge.write') !== 'no'); } catch { /* private mode */ }
switches.forEach(s => s.addEventListener('change', () => {
  setWrite(s.checked);
  try { localStorage.setItem('infoforge.write', s.checked ? 'yes' : 'no'); } catch { /* private mode */ }
  saved('write');
  if (!shown || shown.found?.error) return;
  if (!s.checked) { clearInterval(box.clock); box.hidden = true; }
  else if (shown.answer) showAnswer(shown.answer);
  else if (running) shown.wait();
  else write();
}));
function saved(name) {
  const mark = document.querySelector(`[data-saved=${name}]`);
  mark.textContent = 'Saved';
  clearTimeout(mark.timer);
  mark.timer = setTimeout(() => { mark.textContent = ''; }, 2500);
}
$('theme').addEventListener('change', () => saved('theme'));

const settings = $('settings');
function openSettings() {
  settings.showModal();
  loadStatus().catch(() => showState([stateRow('Library', ['InfoForge is not answering. Is it still running?'], 'bad', 'Not answering')]));
}
$('open-settings').addEventListener('click', openSettings);
$('see-library').addEventListener('click', openSettings);
$('close-settings').addEventListener('click', () => settings.close());
settings.addEventListener('click', event => {       // a press beside the dialog closes it
  if (event.target !== settings) return;
  const at = settings.getBoundingClientRect();
  if (event.clientX < at.left || event.clientX > at.right || event.clientY < at.top || event.clientY > at.bottom) settings.close();
});

// ---- the library and the model: shown, never changed from here
const LOOK = { good: 'ui-badge--success', bad: 'ui-badge--danger', plain: '' };
const stateRow = (name, lines, kind, word) => el('div', { className: 'ui-setting state' },
  el('div', { className: 'ui-setting__text' }, el('div', { className: 'ui-setting__label', textContent: name }),
    ...lines.filter(Boolean).map(t => el('p', { className: 'ui-setting__desc', textContent: plain(t) }))),
  el('div', { className: 'ui-setting__control' }, el('span', { className: `ui-badge ${LOOK[kind]}`, textContent: word })));
const showState = rows => $('status-body').replaceChildren(...rows);
const modelName = name => name === 'llm' ? 'Answering model' : `Answering model (${name})`;
const KEY_STATE = { present: ['plain', 'Key set'], missing: ['plain', 'No key set'], rejected: ['bad', 'Key refused'], unreachable: ['bad', 'Not reachable'] };
const when = seconds => seconds ? `Last answered ${new Date(seconds * 1000).toLocaleString('en', { dateStyle: 'medium', timeStyle: 'short' })}.` : '';

let archives = [];
const archiveRows = () => archives.map(a => stateRow(a.name, [`${a.articles.toLocaleString('en')} pages, copied ${month(a.date)}.`], 'plain', 'Available'));

async function loadStatus() {
  const data = await getJSON('/api/status');
  archives = data.archives;
  showState([
    ...(archives.length ? archiveRows()
      : [stateRow('Library', ['The program that serves the articles is not answering. On its computer, infoforge doctor says why.'], 'bad', 'Not answering')]),
    ...data.keys.map(k => stateRow(modelName(k.name), [when(k.last_worked), k.where === 'not set' ? '' : `Key: ${k.where}`], ...(KEY_STATE[k.state] || ['plain', k.state])))]);
  $('version').textContent = ` (version ${data.version})`;
  const names = data.archives.map(a => `${a.name}, copied ${month(a.date)}`);
  $('archive').textContent = names.length ? `Answers come from ${names.join('; ')}.` : 'The library is offline.';
  $('library-down').hidden = names.length > 0 || !!shown;
}
$('check').addEventListener('click', async () => {
  const check = $('check');
  check.disabled = true;
  check.textContent = 'Checking';
  try {
    const data = await getJSON('/api/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    showState([
      stateRow('Library', data.library.ok ? ['Articles open and the search finds them.', ...data.library.warnings] : data.library.problems,
        data.library.ok ? 'good' : 'bad', data.library.ok ? 'Works' : 'Fault'),
      ...(data.library.ok ? archiveRows() : []),
      ...data.model.map(m => stateRow(modelName(m.name), [m.message], m.ok ? 'good' : 'bad', m.ok ? 'Works' : 'Fault'))]);
  } catch {
    showState([stateRow('InfoForge', ['The page got no reply. Is it still running?'], 'bad', 'Not answering')]);
  }
  check.disabled = false;
  check.textContent = 'Check again';
  check.focus();
});

fromAddress();
loadStatus().catch(() => { $('archive').textContent = 'InfoForge is not answering.'; });
