/* GENERATED part ui-themes.js: CoreForge 3.0.0, drop-in bundle (ui-theme/).
   https://github.com/LaserLloyd/CoreForge . Do not edit this copy: update the whole
   folder (python ui-theme/update.py) and keep app styles in the app.
   body sha256: 146374fb7cee8795 */
/* ui-themes.js: choosing a theme from pictures of them (optional part of CoreForge; needs ui-theme.js and
   ui-components.js). Directions: docs/parts/themes.md

     <div data-ui-themes></div>
     UIComponents.themes(host, { try: true, picture: 'page' });

   Every card carries the theme's own data-palette, so the theme's own colours draw it: no picture
   is stored anywhere, and a new theme has its card at once. */
(function (global) {
  'use strict';
  const UI = global.UIComponents, T = global.UITheme;
  if (!UI || !UI.part || !T || !T.chosen) { global.console.error('ui-themes.js needs ui-theme.js and ui-components.js before it'); return; }
  if (UI.themes) return;
  const doc = global.document, node = UI.node, t = UI.t;
  const GROUND = { oled: 'amoled', dark: 'dark', light: 'light' };
  const lines = (...widths) => widths.map((w) => node('i', { class: 'ui-theme-art__line', style: { width: w + '%' } }));
  const part = (name, ...inside) => node('span', { class: 'ui-theme-art__' + name }, inside);

  const PICTURES = {
    // An app people talk with: a rail, a list, both sides of a conversation and the button to send.
    chat: () => [part('rail', part('dot'), part('dot'), part('dot-on')), part('list', lines(86, 62, 86, 40)),
      part('talk', part('bot', lines(86, 62)), part('me', lines(62)), part('send'))],
    // Any other: a bar with a button, a card, something switched on, something that went well.
    page: () => [part('bar', lines(34), part('button')), part('card', lines(48, 90, 74), part('row', part('switch'), part('good'), part('field')))]
  };

  function palette(theme) {
    return { 'data-palette': theme.slug, 'data-theme': GROUND[theme.ground], 'data-contrast-profile': theme.contrastProfile || 'standard' };
  }
  function art(theme, picture) {
    const own = typeof picture === 'function';
    return node('span', { class: 'ui-theme-art' + (own ? '' : ' ui-theme-art--' + picture), 'aria-hidden': 'true', ...palette(theme) }, own ? picture(theme) : PICTURES[picture]());
  }

  function themes(host, options = {}) {
    if (host.__uiThemes) host.__uiThemes.destroy();
    const o = { picture: 'chat', groups: false, try: false, ...options };
    let cards = [], more = null, timer = 0, two = null, ownRoom = null;
    const mine = () => (o.own !== false && UI.ownColour) || null;      // the part `colour`; it may load later
    const choice = () => mine() && mine().chosen() ? 'own' : T.chosen();

    function card(slug, label, picture, look, badge) {
      return node('button', { class: 'ui-theme-card', type: 'button', role: 'radio', 'data-slug': slug, ...look }, picture,
        node('span', { class: 'ui-theme-card__meta' }, node('span', { class: 'ui-theme-card__name', text: label }), badge && node('span', { class: 'ui-theme-card__mode', text: badge })),
        node('span', { class: 'ui-theme-card__check', 'aria-hidden': 'true' }, UI.icon('check')));
    }
    const themeCard = (theme) => card(theme.slug, theme.name, art(theme, o.picture), palette(theme), o.groups ? '' : t(theme.ground === 'light' ? 'themeLight' : 'themeDark', host));
    function pairArt() {
      const now = T.system();
      return node('span', { class: 'ui-theme-card__pair', 'aria-hidden': 'true', 'data-two': now.light + now.dark }, art(T.theme(now.light), o.picture), art(T.theme(now.dark), o.picture));
    }
    // The person's own: its two sides once it is made, every colour before.
    const ownArt = () => T.own() ? node('span', { class: 'ui-theme-card__pair', 'aria-hidden': 'true', 'data-made': true }, art(T.theme('own-light'), o.picture), art(T.theme('own'), o.picture)) : node('span', { class: 'ui-theme-art ui-theme-art--any', 'aria-hidden': 'true' });
    const ownCard = () => card('own', t('ownColour', host), ownArt(), {});
    const systemCard = () => card('auto', t('matchSystem', host), pairArt(), {});
    // While the page follows the system: which theme by day, and which by night.
    function dayAndNight(all) {
      const field = (word, ground, some) => {
        const pick = node('select', { class: 'ui-select', on: { change: () => { T.set('auto', { [ground]: pick.value }); mark(); if (o.onChoose) o.onChoose('auto'); } } }, some.map((theme) => node('option', { value: theme.slug, text: theme.name })));
        pick.dataset.ground = ground;
        return node('label', { class: 'ui-themes__time' }, node('span', { text: t(word, host) }), pick);
      };
      return node('div', { class: 'ui-themes__times' }, field('themesDay', 'light', all.filter((theme) => theme.ground === 'light')), field('themesNight', 'dark', all.filter((theme) => theme.ground !== 'light')));
    }
    const grid = (list) => node('div', { class: 'ui-themes__grid' }, list);
    function section(list) {
      if (!o.groups) return [grid(list.map(themeCard))];
      return [['themeDark', false], ['themeLight', true]].map(([word, light]) => [word, list.filter((theme) => (theme.ground === 'light') === light)])
        .filter(([, some]) => some.length)
        .map(([word, some]) => node('div', { class: 'ui-themes__group' }, node('p', { class: 'ui-themes__title', text: t(word, host) }), grid(some.map(themeCard))));
    }

    function draw() {
      const own = mine();
      const offered = T.list().filter((theme) => !o.themes || o.themes.includes(theme.slug) || theme.mine), all = offered.filter((theme) => !own || !theme.mine);
      const core = all.some((theme) => theme.set === 'core');
      const folded = (theme) => o.more === false ? false : Array.isArray(o.more) ? o.more.includes(theme.slug) : core && theme.set !== 'core';
      const first = all.filter((theme) => !folded(theme)), rest = all.filter(folded);
      const both = new Set(all.map((theme) => theme.ground === 'light')).size === 2;
      const system = o.system === undefined ? both : o.system;
      const parts = section(first);
      if (system && o.groups) parts.unshift(grid([systemCard()])); else if (system) parts[0].prepend(systemCard());
      if (own) (o.groups ? parts[0] : parts[parts.length - 1]).append(ownCard());
      if (ownRoom) ownRoom.__uiColour.destroy();
      ownRoom = own ? node('div', { class: 'ui-themes__own' }) : null;
      if (own) { own(ownRoom, { onChange: () => { if (o.onChoose) o.onChoose(T.chosen()); } }); parts.push(ownRoom); }
      two = system && both ? dayAndNight(offered) : null;
      if (two) parts.splice(own ? parts.length - 1 : parts.length, 0, two);
      const wasOpen = more && more.open;
      more = rest.length ? node('details', { class: 'ui-details ui-themes__more', on: { toggle: mark } },
        node('summary', {}, node('span', { text: t('themesMore', host) }), node('span', { class: 'ui-themes__names', text: rest.map((theme) => theme.name).join(', ') })),
        node('div', { class: 'ui-themes__rest' }, section(rest))) : null;
      if (more) { parts.push(more); more.open = !!wasOpen; }
      host.replaceChildren(...parts);
      host.setAttribute('aria-label', o.label || t('theme', host));
      cards = [...host.querySelectorAll('.ui-theme-card')];
      // A theme in use is not left out of sight.
      if (more && more.querySelector(`[data-slug="${choice()}"]`)) more.open = true;
      mark();
    }

    const inSight = (c) => !more || more.open || !more.contains(c);
    function mark() {
      const chosen = choice();
      if (ownRoom) {
        ownRoom.hidden = chosen !== 'own';
        const old = host.querySelector('[data-slug="own"]').firstElementChild;
        if (old.hasAttribute('data-made') !== !!T.own()) old.replaceWith(ownArt());
      }
      const stop = cards.find((c) => c.dataset.slug === chosen && inSight(c)) || cards[0];
      if (two) {
        const now = T.system();
        two.hidden = chosen !== 'auto';
        two.querySelectorAll('select').forEach((pick) => { pick.value = now[pick.dataset.ground]; });
        const old = host.querySelector('[data-slug="auto"] > .ui-theme-card__pair');
        if (old.dataset.two !== now.light + now.dark) old.replaceWith(pairArt());
      }
      cards.forEach((c) => { c.setAttribute('aria-checked', String(c.dataset.slug === chosen)); c.tabIndex = c === stop ? 0 : -1; });
    }
    function choose(slug) {
      global.clearTimeout(timer);
      if (slug === 'own') mine().use(); else if (slug === 'auto' && choice() === 'own') T.set('auto', { dark: null, light: null }); else T.set(slug);
      mark();
      if (o.onChoose) o.onChoose(slug);
    }

    /* Trying: the page wears a theme while the pointer or the focus is on its card. */
    const slugOf = (c) => c.dataset.slug === 'own' && T.own() ? (T.theme(T.current()).ground === 'light' ? 'own-light' : 'own') : c.dataset.slug === 'auto' ? T.system()[global.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'] : c.dataset.slug;
    const cardAt = (e) => e.target.closest ? e.target.closest('.ui-theme-card') : null;
    function wear(c, wait) {
      global.clearTimeout(timer);
      timer = global.setTimeout(() => T.preview(c ? slugOf(c) : undefined), wait);
    }
    const focused = () => { const c = doc.activeElement; return host.contains(c) && c.matches('.ui-theme-card:focus-visible') ? c : null; };

    const heard = {
      click(e) { const c = cardAt(e); if (c) choose(c.dataset.slug); },
      keydown(e) {
        const c = cardAt(e);
        if (!c) return;
        if (e.key === 'Escape' && o.try && T.current() !== slugOf(cards.find((x) => x.dataset.slug === choice()) || c)) { e.preventDefault(); e.stopPropagation(); wear(null, 0); return; }
        const seen = cards.filter(inSight), at = seen.indexOf(c), rtl = global.getComputedStyle(host).direction === 'rtl';
        const step = { ArrowDown: 1, ArrowUp: -1, ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1 }[e.key];
        const next = step ? seen[(at + step + seen.length) % seen.length] : e.key === 'Home' ? seen[0] : e.key === 'End' ? seen[seen.length - 1] : null;
        if (!next) return;
        e.preventDefault();
        next.focus();
        if (!o.try) choose(next.dataset.slug);        // a radio group chooses as it goes; while trying, Enter does
      },
      pointerover(e) { const c = o.try && e.pointerType !== 'touch' && cardAt(e); if (c) wear(c, 120); },
      pointerleave() { if (o.try) wear(focused(), 120); },
      focusin(e) { const c = o.try && cardAt(e); if (c && c.matches(':focus-visible')) wear(c, 0); },
      focusout(e) { if (o.try && !host.contains(e.relatedTarget)) wear(null, 0); }
    };
    host.classList.add('ui-themes');
    host.setAttribute('role', 'radiogroup');
    Object.keys(heard).forEach((type) => host.addEventListener(type, heard[type]));
    doc.addEventListener('ui-strings', draw);
    const off = T.onChange((change) => {
      if (change.preview) return;
      const there = more && more.querySelector(`[data-slug="${choice()}"]`);
      if (there) more.open = true;
      mark();
    });
    // A choice that repaints nothing (from the system's theme to that same theme by name) is no change of colour.
    const offChoice = T.onChoice(mark);
    draw();

    return (host.__uiThemes = {
      node: host, update: draw,
      destroy() {
        global.clearTimeout(timer);
        if (o.try) T.preview();
        Object.keys(heard).forEach((type) => host.removeEventListener(type, heard[type]));
        doc.removeEventListener('ui-strings', draw);
        off(); offChoice(); if (ownRoom) ownRoom.__uiColour.destroy();
        host.replaceChildren(); host.classList.remove('ui-themes'); host.removeAttribute('role'); host.removeAttribute('aria-label');
        host.__uiThemes = null;
      }
    });
  }

  UI.themes = themes;
  const list = (text) => text ? text.split(',').map((s) => s.trim()) : undefined;
  UI.wire('[data-ui-themes]', (host) => {
    if (host.__uiThemes) return;
    const d = host.dataset;
    themes(host, {
      try: 'try' in d, groups: 'groups' in d, picture: d.picture || 'chat', themes: list(d.themes), label: d.label,
      more: d.more === 'false' ? false : list(d.more), system: d.system === undefined ? undefined : d.system !== 'false', own: d.own !== 'false'
    });
  });
  UI.part('themes', /*@version*/'3.0.0', true);
})(window);
