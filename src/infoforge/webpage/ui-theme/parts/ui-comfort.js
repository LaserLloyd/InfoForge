/* GENERATED part ui-comfort.js: ThemeForge 2.6.1, drop-in bundle (ui-theme/).
   https://github.com/LaserLloyd/ThemeForge . Do not edit this copy: update the whole
   folder (python ui-theme/update.py) and keep app styles in the app.
   body sha256: f937d93e13725a7b */
/* ui-comfort.js: settings for reading comfort (optional part of ThemeForge; needs ui-theme.js and ui-components.js).
   Directions: docs/parts/comfort.md

     <div data-ui-comfort></div>                       every setting, with a few lines to try them on
     <div class="ui-settings" data-ui-comfort="text,motion"></div>      those two, as rows of a group you have

   UITheme.comfort() keeps the choices and puts them on the page before the first paint; this part only
   shows them. So an app may as well have switches of its own. */
(function (global) {
  'use strict';
  const UI = global.UIComponents, T = global.UITheme;
  if (!UI || !UI.part || !T || !T.comfort) { global.console.error('ui-comfort.js needs ui-theme.js and ui-components.js before it'); return; }
  if (UI.comfort) return;
  const doc = global.document, node = UI.node, t = UI.t;

  // Each setting: its words, and its choices as [value, word]. 'auto' is as the app and the system have it.
  const ROWS = {
    text: { label: 'comfortText', note: 'comfortTextNote', keys: 'font zoom', choices: [['small', 'comfortSmall'], ['auto', 'comfortStandard'], ['large', 'comfortLarge'], ['larger', 'comfortLarger'], ['largest', 'comfortLargest']] },
    lines: { label: 'comfortLines', choices: [['tight', 'comfortTight'], ['auto', 'comfortStandard'], ['wide', 'comfortWide'], ['wider', 'comfortWider']] },
    font: { label: 'comfortFont', note: 'comfortFontNote', keys: 'typeface dyslexia', choices: [['auto', 'comfortFontTheme'], ['easy', 'comfortFontEasy'], ['system', 'comfortFontSystem'], ['serif', 'comfortFontSerif'], ['dyslexic', 'OpenDyslexic']] },
    density: { label: 'comfortDensity', note: 'comfortDensityNote', keys: 'compact spacing', choices: [['compact', 'comfortCompact'], ['auto', 'comfortStandard'], ['spacious', 'comfortSpacious']] },
    contrast: { label: 'comfortContrast', choices: [['auto', 'comfortSystem'], ['more', 'comfortMore'], ['standard', 'comfortStandard']] },
    motion: { label: 'comfortMotion', note: 'comfortMotionNote', keys: 'animation', choices: [['auto', 'comfortSystem'], ['reduce', 'comfortLess'], ['full', 'comfortFull']] },
    transparency: { label: 'comfortSolid', note: 'comfortSolidNote', keys: 'transparency glass blur', on: 'reduce' }
  };
  let count = 0;

  // A font is there when it measures otherwise than what the browser takes in its place.
  function hasFont(name) {
    const pen = doc.createElement('canvas').getContext('2d');
    const wide = (stack) => { pen.font = '40px ' + stack; return pen.measureText('mmMWil10').width; };
    return ['monospace', 'serif'].every((other) => wide(`"${name}", ${other}`) !== wide(other));
  }

  function comfort(host, { only = Object.keys(ROWS), sample = true, reset = true, onChange = null } = {}) {
    if (host.__uiComfort) host.__uiComfort.destroy();
    const id = 'ui-comfort-' + (++count);
    const bare = host.matches('.ui-settings');      // a group the app has: the rows alone
    let again = null;

    const change = (name, value) => { const now = T.comfort({ [name]: value }); if (onChange) onChange(now); };

    function row(name) {
      const r = ROWS[name], label = `${id}-${name}`, note = r.note ? label + '-note' : null;
      const control = r.on
        ? node('input', { type: 'checkbox', role: 'switch', class: 'ui-switch', id: label + '-on', 'data-comfort': name, 'aria-describedby': note, on: { change: (e) => change(name, e.target.checked ? r.on : 'auto') } })
        : node('div', { class: 'ui-comfort__choices', role: 'radiogroup', 'aria-labelledby': label, 'aria-describedby': note, 'data-comfort': name },
          r.choices.filter(([value]) => value !== 'dyslexic' || T.comfort().font === value || hasFont('OpenDyslexic')).map(([value, word]) => node('label', { class: 'ui-comfort__choice', 'data-value': value },
            node('input', { type: 'radio', name: label, value, on: { change: () => change(name, value) } }), node('span', { text: t(word, host) }))));
      return node('div', { class: 'ui-setting ui-comfort__row', 'data-keywords': r.keys },
        node('div', { class: 'ui-setting__text' },
          node('div', { class: 'ui-setting__label' }, r.on ? node('label', { for: label + '-on', text: t(r.label, host) }) : node('span', { id: label, text: t(r.label, host) })),
          note && node('p', { class: 'ui-setting__desc', id: note, text: t(r.note, host) })),
        node('div', { class: 'ui-setting__control' }, control));
    }

    function lines() {
      return node('div', { class: 'ui-comfort__sample ui-card' },
        node('p', { class: 'ui-heading', text: t('comfortSample', host) }),
        node('p', { class: 'ui-comfort__words', text: t('comfortSampleText', host) }),
        node('div', { class: 'ui-comfort__more' }, node('span', { class: 'ui-btn ui-btn--primary ui-btn--sm', 'aria-hidden': 'true', text: t('ok', host) }), node('span', { class: 'ui-btn ui-btn--sm', 'aria-hidden': 'true', text: t('cancel', host) }), node('span', { class: 'ui-badge ui-badge--success', 'aria-hidden': 'true', text: t('copied', host) })));
    }

    function draw() {
      const rows = only.map(row);
      again = reset && !bare ? node('button', { type: 'button', class: 'ui-btn ui-btn--ghost ui-btn--sm ui-comfort__reset', text: t('comfortReset', host), on: { click: () => { const now = T.comfort(Object.fromEntries(only.map((n) => [n, 'auto']))); if (onChange) onChange(now); } } }) : null;
      if (bare) { host.querySelectorAll(':scope > .ui-comfort__row').forEach((r) => r.remove()); host.append(...rows); }
      else host.replaceChildren(...[sample && lines(), node('div', { class: 'ui-settings' }, rows), again].filter(Boolean));
      mark();
    }
    function mark() {
      const now = T.comfort();
      host.querySelectorAll('[data-comfort]').forEach((n) => {
        const name = n.dataset.comfort, value = now[name];
        if (ROWS[name].on) n.checked = value === ROWS[name].on;
        else {
          // "comfortable" has no choice of its own here: it is what most apps start with.
          const field = n.querySelector(`input[value="${value}"]`) || n.querySelector('input[value="auto"]');
          field.checked = true;
        }
      });
      if (again) again.disabled = only.every((name) => now[name] === 'auto');
    }

    if (!bare) host.classList.add('ui-comfort');
    draw();
    doc.addEventListener('ui-comfort-change', mark);
    doc.addEventListener('ui-strings', draw);
    return (host.__uiComfort = {
      node: host,
      destroy() {
        doc.removeEventListener('ui-comfort-change', mark);
        doc.removeEventListener('ui-strings', draw);
        if (bare) host.querySelectorAll(':scope > .ui-comfort__row').forEach((r) => r.remove()); else { host.replaceChildren(); host.classList.remove('ui-comfort'); }
        host.__uiComfort = null;
      }
    });
  }

  UI.comfort = comfort;
  UI.wire('[data-ui-comfort]', (host) => {
    if (host.__uiComfort) return;
    const only = host.dataset.uiComfort.split(',').map((s) => s.trim()).filter(Boolean);
    comfort(host, { only: only.length ? only : undefined, sample: host.dataset.sample !== 'false', reset: host.dataset.reset !== 'false' });
  });
  UI.part('comfort', /*@version*/'2.6.1', true);
})(window);
