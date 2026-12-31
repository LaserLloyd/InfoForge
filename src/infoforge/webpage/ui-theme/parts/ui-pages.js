/* GENERATED part ui-pages.js: ThemeForge 2.6.2, drop-in bundle (ui-theme/).
   https://github.com/LaserLloyd/ThemeForge . Do not edit this copy: update the whole
   folder (python ui-theme/update.py) and keep app styles in the app.
   body sha256: e59cc9ebef408519 */
/* ui-pages.js: views and pages that slide or fade into each other (optional part of ThemeForge; needs
   ui-components.js). Directions: docs/parts/pages.md

     UIComponents.transition(() => show('job'), { type: 'forward', shared: [row, () => heading] });

   From page to page nothing has to be called: ui-pages.css switches it on, and ui-theme.js, which is there
   before the new page is drawn, gives it its direction and its shared elements. A browser without view
   transitions, and a person who asked for less motion, get the plain change. */
(function (global) {
  'use strict';
  const UI = global.UIComponents;
  if (!UI || !UI.part) { global.console.error('ui-pages.js needs ui-components.js before it'); return; }
  if (UI.transition) return;
  const doc = global.document, root = doc.documentElement, history = global.navigation;
  let count = 0, went = null, latest = null;

  // Back or Forward was pressed: known for as long as the page answers it (popstate).
  if (history) history.addEventListener('currententrychange', (e) => {
    if (e.navigationType !== 'traverse' || !e.from) return;
    went = history.currentEntry.index < e.from.index ? 'back' : 'forward';
    global.setTimeout(() => { went = null; }, 100);
  });

  const pairs = (shared) => !shared ? [] : Array.isArray(shared) ? [['item', shared]] : shared.nodeType ? [['item', [shared, shared]]] : Object.entries(shared);
  const find = (what) => typeof what === 'function' ? what() : what;

  // One element on each side carries the same name, and the browser moves the one into the other.
  function named(list, side, run) {
    return list.map(([key, pair]) => {
      const el = find(pair[side]), name = `ui-shared-${run}-${key}`;
      if (!el) return () => {};
      el.style.viewTransitionName = name;
      el.style.viewTransitionClass = key === 'picture' ? 'ui-shared ui-shared-picture' : 'ui-shared';
      return () => { if (el.style.viewTransitionName === name) { el.style.viewTransitionName = ''; el.style.viewTransitionClass = ''; } };
    });
  }

  function transition(change, { type = went || 'fade', shared = null, within = null } = {}) {
    if (!doc.startViewTransition || UI.still()) {
      const changed = new Promise((ok) => ok(change()));
      return { changed, finished: changed.then(() => {}, () => {}), skip() {} };
    }
    const run = ++count, list = pairs(shared);
    const view = within || doc.querySelector('[data-ui-view=""]:not(a)');
    const had = view ? view.style.viewTransitionName : '';
    if (view) view.style.viewTransitionName = 'ui-view';
    root.setAttribute('data-ui-going', type);
    root.toggleAttribute('data-ui-within', !!view);
    let undo = named(list, 0, run), answer;
    const moving = latest = doc.startViewTransition(async () => {
      answer = await change();
      undo.forEach((f) => f());
      undo = named(list, 1, run);
    });
    const changed = moving.updateCallbackDone.then(() => answer);
    const finished = moving.finished.catch(() => {}).then(() => {
      undo.forEach((f) => f());
      if (latest !== moving) return;                        // the next one is already under way
      if (view) view.style.viewTransitionName = had;
      root.removeAttribute('data-ui-going'); root.removeAttribute('data-ui-within');
    });
    moving.ready.catch(() => {});                           // skipped, by the next one or a hidden tab
    return { changed, finished, skip: () => moving.skipTransition() };
  }

  // A link that says which way it goes: <a href="/jobs" data-ui-going="back">. The next page reads it.
  doc.addEventListener('click', (e) => {
    const link = e.target.closest ? e.target.closest('a[data-ui-going]') : null;
    if (link) try { global.sessionStorage.setItem('ui-going', link.dataset.uiGoing); } catch (err) { /* blocked: forward */ }
  });

  UI.transition = transition;
  UI.part('pages', /*@version*/'2.6.2', true);
})(window);
