/* GENERATED component helpers: ThemeForge 2.5.0, drop-in bundle (ui-theme/).
   https://github.com/LaserLloyd/ThemeForge . Do not edit this copy: update the whole
   folder (python ui-theme/update.py) and keep app styles in the app.
   body sha256: b1c55dc40971cd5e */
/* ============================================================================
   ui-components.js — behaviour for the component layer (optional) · ThemeForge
   ----------------------------------------------------------------------------
   Themed dialogs and toasts, a copy-to-clipboard helper, inline field
   validation, settings-row wiring, the icon helpers and a string table for all
   of them. Load it anywhere (defer is fine):

     <script src="ui-theme/ui-components.js" defer></script>

     if (await UIComponents.confirm({ title: 'Delete job?', message: 'This cannot be undone.',
                                      confirmLabel: 'Delete', danger: true })) { ... }
     await UIComponents.alert('Saved.');
     const name = await UIComponents.prompt({ title: 'Rename', value: 'draft-1' });  // null on cancel
     // dismissable: true on any of the three: a press outside the box cancels
     UIComponents.toast('Settings saved', { kind: 'success' });  // kind: info|success|warning|danger
     UIComponents.toast('Message deleted', { action: { label: 'Undo', onClick: restore } });
     UIComponents.toastLog();                               // every toast so far, newest last

     await UIComponents.copy(button);                       // copies .ui-copy / .ui-codeblock text
     UIComponents.validate(input, 'Enter a port from 1 to 65535.');   // aria-invalid + message
     UIComponents.validate(input, null);                    // clear it
     UIComponents.setting(row, { default: '8080' });        // "reset to default" for a .ui-setting
     UIComponents.settingState(row, 'saved');               // saving | saved | error, beside the control
     UIComponents.settingsPage(page);                       // a .ui-settings-page: sections and search (init() runs it)
     UIComponents.saveBar(bar, { watch: form, onSave: send }); // a .ui-savebar for fields saved together

     button.append(UIComponents.icon('trash'));             // <svg class="ui-icon"> from icons.svg
     UIComponents.iconFor('🗑️');                            // 'trash' (null when no icon means it)
     UIComponents.emojify(message, 'text');                 // emoji as icons | text colour | colour
     <div data-ui-emoji="icon">                             // the same, run by init()

     Wired by itself once loaded (no calls needed): menus (.ui-menu[popover]) take
     the keyboard and sit next to their button; tooltips hide on Esc; toolbars and
     tablists with data-ui-roving get arrow keys; .ui-search__clear empties its
     field; .ui-dialog__close and .ui-dialog__handle close their dialog (the handle
     also by dragging it down); .ui-textarea--auto and .ui-composer__input grow
     with their text where CSS cannot do it (UIComponents.autosize).

   Nothing here writes a style attribute or injects a <style>: positions are set
   through the CSSOM, so a page with a strict Content-Security-Policy (no
   'unsafe-inline' for styles) works.

   Icons come from icons.svg next to this file; data-icons="<url>" on the script tag
   points elsewhere. On another origin (a CDN) the sprite is fetched once and put in
   the page, because <use> cannot reach across origins.

   Every string is set as text, never as HTML, so it is safe to show user
   input. A string argument is shorthand for { message: string }.

   Words this file puts on the page (Cancel, OK, Copy, Copied, Reset to default, ...)
   come from a string table, so an app can translate them:

     UIComponents.setStrings({ cancel: 'キャンセル', ok: 'OK' });   // merge overrides
     await UIComponents.loadLocale('ja');          // fetches locales/ja.json next to this file
     <script src=".../ui-components.js" data-locale="ja">     // that language, whatever <html lang> says
     <script src=".../ui-components.js" data-locale="auto">   // <html lang>, also a language you added
     <script src=".../ui-components.js" data-locale="off">    // English until you load one
     <html data-ui-str-cancel="Annuler">           // any element: its subtree uses this word

   With no data-locale the words follow the page too: when <html lang> is one of the shipped
   languages, its file is loaded by itself, and again when lang changes. That stops as soon
   as the app calls loadLocale(), and words set with setStrings() are kept.

   Order of precedence for a word: a data-ui-str-<key> attribute on the element
   or an ancestor, then setStrings()/loadLocale(), then the English default.
   Placeholders like {name} are filled from the call. ui-theme/locales/ holds
   en.json (the defaults) and one file each for ar, de, es, fr, ja, pt and zh.
   ============================================================================ */
(function (global) {
  'use strict';
  // Loaded twice (two script tags, a bundler and a tag): keep the first copy, or every
  // document listener would run twice.
  if (global.UIComponents) return;

  var doc = global.document;
  var script = doc.currentScript;
  var base = script && script.src ? script.src.replace(/[^\/]*$/, '') : '';

  /* ---- Strings ---------------------------------------------------------- */

  // Keep in step with locales/en.json (the browser tests compare them).
  var DEFAULTS = {
    cancel: 'Cancel',
    ok: 'OK',
    confirm: 'Confirm',
    input: 'Input',
    message: 'Message',
    value: 'Value',
    copy: 'Copy',
    copied: 'Copied',
    copyFailed: 'Copy failed',
    reset: 'Reset to default',
    resetNamed: 'Reset {name} to default',
    basic: 'Basic',
    advanced: 'Advanced',
    setByEnv: 'Set by environment',
    close: 'Close',
    dismiss: 'Dismiss',
    clear: 'Clear',
    notifications: 'Notifications',
    code: 'Code',
    table: 'Table',
    theme: 'Theme',
    matchSystem: 'Match system',
    themesCore: 'Core',
    themesOptIn: 'Opt-in',
    back: 'Back',
    save: 'Save changes',
    discard: 'Discard changes',
    saving: 'Saving…',
    saved: 'Saved',
    notSaved: 'Not saved. Try again.',
    unsaved: 'Unsaved changes: {count}',
    settingsFound: 'Settings found: {count}',
    settingsNone: 'No setting matches “{query}”.',
    timeNow: 'just now',
    faultTitle: 'That did not work',
    faultRetry: 'Try again',
    faultDetails: 'Details',
    // the windows part
    // the viewer part
    menu: 'Menu',
    // the select part
    // the picker, files, live, forms, board and other parts
    // the update part
  };
  // The languages in locales/ besides English (a test compares them with the folder).
  var SHIPPED = ['ar', 'de', 'es', 'fr', 'ja', 'pt', 'zh'];
  var table = {};
  var appWords = {};  // words the app set itself: a file loaded by the page's lang keeps them

  function resetStrings() {
    table = {};
    appWords = {};
    for (var k in DEFAULTS) if (Object.prototype.hasOwnProperty.call(DEFAULTS, k)) table[k] = DEFAULTS[k];
    return strings();
  }

  function strings() {
    var copy = {};
    for (var k in table) if (Object.prototype.hasOwnProperty.call(table, k)) copy[k] = table[k];
    return copy;
  }

  function merge(map, own) {
    if (map && typeof map === 'object') {
      for (var k in map) {
        if (Object.prototype.hasOwnProperty.call(map, k) && k.charAt(0) !== '$' && typeof map[k] === 'string') {
          if (own === false && Object.prototype.hasOwnProperty.call(appWords, k)) continue;
          table[k] = map[k];
          if (own) appWords[k] = true;
          else delete appWords[k];  // loadLocale() replaced it
        }
      }
    }
    labelPickers();
    // The other parts write their words again.
    if (typeof global.CustomEvent === 'function') doc.dispatchEvent(new global.CustomEvent('ui-strings'));
    return strings();
  }

  function setStrings(map) { return merge(map, true); }

  // The theme picker's own words ("Match system") belong to ui-theme.js, which has no string
  // table: hand it ours.
  function labelPickers() {
    var T = global.UITheme;
    if (!T || typeof T.setLabels !== 'function') return;
    // English is what the picker has already, unless we changed it: the app may have set its own.
    var words = {}, keys = { label: 'theme', systemLabel: 'matchSystem', coreLabel: 'themesCore', optInLabel: 'themesOptIn' };
    for (var k in keys) {
      var w = t(keys[k]), foreign = w !== DEFAULTS[keys[k]];
      if (foreign || given[k]) words[k] = w;
      given[k] = foreign;
    }
    T.setLabels(words);
  }
  var given = {};

  // Names a control with no text; again when the language changes, unless the app renamed it.
  function name(node, key) {
    var now = node.getAttribute('aria-label');
    if (now !== null && now !== node.__uiNamed) return;
    node.__uiNamed = t(key, node);
    node.setAttribute('aria-label', node.__uiNamed);
  }

  function kebab(key) {
    return key.replace(/([A-Z])/g, function (c) { return '-' + c.toLowerCase(); });
  }

  // A word by key. `el` (optional) lets a data-ui-str-<key> attribute on it or an
  // ancestor win; `vars` fills {placeholders}.
  function t(key, el, vars) {
    var text = null;
    if (el && el.closest) {
      var holder = el.closest('[data-ui-str-' + kebab(key) + ']');
      if (holder) text = holder.getAttribute('data-ui-str-' + kebab(key));
    }
    if (text === null) text = doc.documentElement.getAttribute('data-ui-str-' + kebab(key));
    if (text === null) text = Object.prototype.hasOwnProperty.call(table, key) ? table[key] : (DEFAULTS[key] || key);
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (m, name) {
        return Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : m;
      });
    }
    return text;
  }

  function locale() {
    return doc.documentElement.lang || (global.navigator && global.navigator.language) || 'en';
  }

  // Fetch <this file's folder>/locales/<lang>.json and merge it over the current words.
  // Tries the full tag (pt-BR) then the language (pt). English is built in:
  // loadLocale('en') restores it. Resolves true when a file was applied.
  // Only the newest loadLocale() call applies (an app's loadLocale('ja') and
  // data-locale="auto" may both be in flight), and a language file's words replace the
  // previous file's: a word the new file lacks goes back to English, while words set with
  // setStrings() that no earlier file set survive. A call that finds no file leaves the
  // words as they are.
  var localeCall = 0;
  var localeWords = [];

  function loadLocale(lang, url) {
    follow = false;  // the app chooses from here on
    return load(lang, url, false);
  }

  function load(lang, url, auto) {
    var call = ++localeCall;
    lang = String(lang || locale()).toLowerCase().replace(/_/g, '-');
    if (!url && /^en(-|$)/.test(lang)) {  // English is built in
      if (auto) forget({});
      else resetStrings();
      localeWords = [];
      labelPickers();
      init(doc);
      return Promise.resolve(true);
    }
    if (typeof global.fetch !== 'function') return Promise.resolve(false);
    var tries = url ? [url] : [base + 'locales/' + lang + '.json'];
    if (!url && lang.indexOf('-') > 0) tries.push(base + 'locales/' + lang.split('-')[0] + '.json');
    function attempt(i) {
      if (i >= tries.length) {
        if (auto && localeWords.length) {  // the page changed to a language without a file: English, not the last one
          forget({});
          localeWords = [];
          labelPickers();
          init(doc);
        }
        return Promise.resolve(false);
      }
      return global.fetch(tries[i], { credentials: 'same-origin' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function (map) {
        if (call !== localeCall) return false;  // a later call won
        forget(map);
        merge(map, auto ? false : undefined);
        localeWords = Object.keys(map).filter(function (k) { return k.charAt(0) !== '$' && typeof map[k] === 'string'; });
        init(doc);
        return true;
      }).catch(function () { return call === localeCall ? attempt(i + 1) : false; });
    }
    return attempt(0);
  }

  // Words of the previous language file that `map` does not replace go back to English.
  function forget(map) {
    for (var w = 0; w < localeWords.length; w++) {
      var key = localeWords[w];
      if (Object.prototype.hasOwnProperty.call(map, key) || Object.prototype.hasOwnProperty.call(appWords, key)) continue;
      if (Object.prototype.hasOwnProperty.call(DEFAULTS, key)) table[key] = DEFAULTS[key];
      else delete table[key];
    }
  }

  // The words follow <html lang> until the app says otherwise. Only a language that ships is
  // asked for, so a page in English or in any other language costs no request.
  // data-locale="auto" is the app saying that its languages are there, its own files included
  // (locales/nl.json, locales/zh-tw.json): any language is asked for, the browser's when the
  // page names none.
  var follow = false;
  var TRADITIONAL = /^zh[-_](?!hans\b)(.*[-_])?(hant|tw|hk|mo)\b/i;  // zh.json is Simplified Chinese: not for these pages unasked
  var followed = null;
  function followPage() {
    if (!follow) return;
    var base2 = String(doc.documentElement.lang || '').toLowerCase().split(/[-_]/)[0];
    var want = wanted === 'auto' ? locale().toLowerCase() : SHIPPED.indexOf(base2) >= 0 && !TRADITIONAL.test(doc.documentElement.lang) ? base2 : 'en';
    if (/^en(-|$)/.test(want)) want = 'en';
    if (want === followed || (want === 'en' && followed === null)) return;
    followed = want;
    load(want, null, true);
  }

  // Locale-aware numbers and dates (Intl), in the page's language.
  function formatNumber(value, options) {
    try { return new Intl.NumberFormat(locale(), options).format(value); } catch (e) { return String(value); }
  }

  function formatDate(value, options) {
    var d = value instanceof Date ? value : new Date(value);
    try {
      return new Intl.DateTimeFormat(locale(), options || { dateStyle: 'medium', timeStyle: 'short' }).format(d);
    } catch (e) { return String(value); }
  }

  /* ---- DOM helpers ------------------------------------------------------ */

  // A size as people read it, 1000 to the step: 512 bytes, 1.5 kB, 41 GB.
  function fileSize(bytes) {
    var units = ['byte', 'kilobyte', 'megabyte', 'gigabyte', 'terabyte'];
    var n = Math.max(0, +bytes || 0), i = 0;
    while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
    try { return new Intl.NumberFormat(locale(), { style: 'unit', unit: units[i], unitDisplay: i ? 'short' : 'long', maximumFractionDigits: n < 10 && i ? 1 : 0 }).format(n); } catch (e) { return Math.round(n * 10) / 10 + ' ' + ['B', 'kB', 'MB', 'GB', 'TB'][i]; }
  }



  function el(tag, cls, text) {
    var node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text != null && text !== '') node.textContent = String(text);
    return node;
  }

  // Take an element out of sight through the CSSOM (allowed under a strict CSP, where a
  // style attribute is not). `fixed` keeps a focusable helper from scrolling the page.
  function hide(node, fixed) {
    var st = node.style;
    st.position = fixed ? 'fixed' : 'absolute';
    st.top = '0';
    st.insetInlineStart = '0';
    st.width = fixed ? '1px' : '0';
    st.height = fixed ? '1px' : '0';
    st.padding = '0';
    st.border = '0';
    st.overflow = 'hidden';
    st.opacity = '0';
  }

  function options(arg) {
    return typeof arg === 'object' && arg !== null ? arg : { message: arg == null ? '' : String(arg) };
  }

  var uid = 0;

  // A polite live region for messages that have no element of their own
  // (copied, a validation error). Reusing one node lets screen readers announce
  // each change.
  var live = null;
  var liveTimer = null;

  // While a modal <dialog> is open the rest of the page is inert: nothing there can
  // take focus or a selection, and screen readers skip it. A node these helpers add
  // goes into the dialog that holds `node`, else the topmost open modal, else <body>.
  function layer(node) {
    var d = node && node.closest ? node.closest('dialog[open]') : null;
    if (d) return d;
    var open = doc.querySelectorAll('dialog[open]');
    for (var i = open.length - 1; i >= 0; i--) {
      var modal = false;
      try { modal = open[i].matches(':modal'); } catch (e) { modal = false; }
      if (modal) return open[i];
    }
    return doc.body;
  }

  function liveNode() {
    var node = el('div', 'ui-visually-hidden');
    node.setAttribute('role', 'status');
    node.setAttribute('aria-live', 'polite');
    node.setAttribute('data-ui-live', '');
    // Out of sight without the stylesheet too.
    var st = node.style;
    st.position = 'absolute';
    st.width = st.height = '1px';
    st.overflow = 'hidden';
    st.clipPath = 'inset(50%)';
    return node;
  }

  function fire(control, type) {
    var e;
    try { e = new global.Event(type, { bubbles: true }); } catch (err) { e = doc.createEvent('Event'); e.initEvent(type, true, false); }
    control.dispatchEvent(e);
  }

  function usable(node) {
    return !node.disabled && node.getAttribute('aria-disabled') !== 'true' && !node.hidden &&
      node.getClientRects().length > 0;
  }

  function fill(node, key, vars) {
    if (!node) return;
    var word = t(key, node, vars);
    if (node.firstElementChild && !node.textContent.trim()) {
      if (!node.hasAttribute('aria-label') || node.__uiWord) {
        node.setAttribute('aria-label', word);
        node.__uiWord = true;
        if (!node.hasAttribute('role') && !/^(BUTTON|A)$/.test(node.tagName)) node.setAttribute('role', 'img');
      }
      return;
    }
    if (!node.textContent.trim() || node.__uiWord) {
      node.textContent = word;
      node.__uiWord = true;
    }
  }

  function hidePop(pop) {
    try { pop.hidePopover(); } catch (e) { /* not open */ }
  }

  /* ---- What is open on top of the page ---------------------------------- */

  // Parts that put something over the page (a picture viewer, a window on a phone) say so here,
  // so one place knows what Escape and Back should close, and an app that locks can close it all.
  var openLayers = [];

  // pushLayer({ node, close }) returns a function that takes the entry off again.
  function pushLayer(entry) {
    openLayers.push(entry);
    return function () {
      var i = openLayers.indexOf(entry);
      if (i >= 0) openLayers.splice(i, 1);
    };
  }

  // Closes everything above the page, newest first: registered layers, dialogs, popovers.
  // Call it before an app draws its own lock screen: a dialog in the browser's top layer
  // shows above any z-index.
  function closeLayers() {
    openLayers.slice().reverse().forEach(function (entry) {
      try { entry.close(); } catch (e) { global.console.error('UIComponents: closing a layer failed', e); }
    });
    openLayers = [];
    var pops = doc.querySelectorAll('[popover]:not(.ui-toasts)');
    for (var p = 0; p < pops.length; p++) hidePop(pops[p]);
    var boxes = doc.querySelectorAll('dialog[open]');
    for (var i = boxes.length - 1; i >= 0; i--) boxes[i].close('cancel');
  }

  // Is a dialog, menu or registered layer open? Escape belongs to that one first.
  function layerOpen(except) {
    if (openLayers.some(function (entry) { return entry.node !== except; })) return true;
    if (doc.querySelector('dialog[open]')) return true;
    var pops = doc.querySelectorAll('.ui-menu[popover], .ui-popover[popover]');
    for (var i = 0; i < pops.length; i++) {
      try { if (pops[i].matches(':popover-open')) return true; } catch (e) { return false; }
    }
    return false;
  }

  // announce(message[, node]): `node` (optional) is where the message comes from, so a
  // message from inside a modal dialog is spoken from inside it.
  function announce(message, node) {
    if (!message) return;
    var host = layer(node);
    var region;
    if (host === doc.body) {
      if (!live || !live.isConnected) {
        live = liveNode();
        doc.body.appendChild(live);
      }
      region = live;
    } else {
      region = host.querySelector('[data-ui-live]');
      if (!region) {
        region = liveNode();
        host.appendChild(region);
      }
    }
    region.textContent = '';
    global.clearTimeout(liveTimer);
    // A region that has just been added is not yet watched by every screen reader: give
    // it time before the words go in, and never add and fill it in one step.
    var fresh = !region.__uiSeen;
    region.__uiSeen = true;
    liveTimer = global.setTimeout(function () { region.textContent = String(message); }, fresh ? 250 : 30);
  }

  // The page's live region, added once and kept, so the first message is heard too.
  function ensureLive() {
    if (!doc.body) return;
    if (!live || !live.isConnected) {
      live = liveNode();
      doc.body.appendChild(live);
    }
    if (!live.__uiSeen) global.setTimeout(function () { live.__uiSeen = true; }, 250);
  }

  /* ---- Dialogs ---------------------------------------------------------- */

  // Whether a pointer event on a dialog element fell on its backdrop.
  function onBackdrop(d, e) {
    var r = d.getBoundingClientRect();
    return e.target === d && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom);
  }

  // <dialog closedby="any">, for the browsers that do not know it yet: a press that begins and ends
  // beside the dialog closes it.
  if (global.HTMLDialogElement && !('closedBy' in global.HTMLDialogElement.prototype)) {
    var beside = null;
    doc.addEventListener('pointerdown', function (e) {
      var d = e.target && e.target.matches && e.target.matches('dialog[open][closedby="any"]') ? e.target : null;
      beside = d && onBackdrop(d, e) ? d : null;
    });
    doc.addEventListener('click', function (e) {
      if (beside && e.target === beside && onBackdrop(beside, e)) { if (beside.requestClose) beside.requestClose(); else beside.close(); }
      beside = null;
    });
  }

  // One modal at a time; each call resolves with the result of its own dialog.
  function modal(kind, arg) {
    var o = options(arg);
    var id = 'ui-dialog-' + (++uid);
    return new Promise(function (resolve) {
      var dialog = el('dialog', 'ui-dialog');
      var form = el('form');
      form.method = 'dialog';
      if (o.title) {
        var h = el('h2', 'ui-dialog__title', o.title);
        h.id = id + '-title';
        dialog.setAttribute('aria-labelledby', h.id);
        form.appendChild(h);
      } else if (o.message && !o.label && kind !== 'prompt') {
        // No title: the question itself is the name, in the reader's language already.
        dialog.setAttribute('aria-labelledby', id + '-body');
      } else {
        dialog.setAttribute('aria-label', o.label || t(kind === 'confirm' ? 'confirm' : kind === 'prompt' ? 'input' : 'message'));
      }
      var body = el('div', 'ui-dialog__body');
      body.id = id + '-body';
      if (o.message) body.appendChild(el('p', null, o.message));
      if (dialog.getAttribute('aria-labelledby') !== body.id) dialog.setAttribute('aria-describedby', body.id);
      var input = null;
      if (kind === 'prompt') {
        input = el('input', 'ui-input');
        input.type = o.type || 'text';
        input.value = o.value == null ? '' : String(o.value);
        if (o.placeholder) input.placeholder = o.placeholder;
        input.setAttribute('aria-label', o.label || o.title || o.message || t('value'));
        body.appendChild(input);
      }
      form.appendChild(body);

      var actions = el('div', 'ui-dialog__actions');
      if (kind !== 'alert') {
        var cancel = el('button', 'ui-btn', o.cancelLabel || t('cancel', doc.activeElement));
        cancel.value = 'cancel';
        actions.appendChild(cancel);
      }
      var ok = el('button', 'ui-btn ' + (o.danger ? 'ui-btn--danger' : 'ui-btn--primary'),
                  o.confirmLabel || t('ok', doc.activeElement));
      ok.value = 'ok';
      actions.appendChild(ok);
      form.appendChild(actions);
      dialog.appendChild(form);
      var dialogLive = liveNode();  // so a message while it is open is spoken from inside it
      dialog.appendChild(dialogLive);
      global.setTimeout(function () { dialogLive.__uiSeen = true; }, 250);

      var previous = doc.activeElement;
      dialog.addEventListener('close', function () {
        var accepted = dialog.returnValue === 'ok';
        dialog.remove();
        if (previous && typeof previous.focus === 'function') {
          try { previous.focus(); } catch (e) { /* element gone */ }
        }
        if (kind === 'confirm') resolve(accepted);
        else if (kind === 'prompt') resolve(accepted ? input.value : null);
        else resolve();
      });
      // Enter in the prompt's field submits as OK, except the Enter that commits an IME
      // composition (Japanese, Chinese, Korean input), which must not close the dialog.
      if (input) {
        input.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); dialog.close('ok'); }
        });
      }
      // dismissable: a press outside answers as Cancel does. Both ends of the press must be
      // outside, so a selection dragged out of the field does not throw the text away.
      if (o.dismissable) {
        var pressed = false;
        dialog.addEventListener('pointerdown', function (e) { pressed = onBackdrop(dialog, e); });
        dialog.addEventListener('click', function (e) { if (pressed && onBackdrop(dialog, e)) dialog.close('cancel'); });
      }
      doc.body.appendChild(dialog);
      dialog.returnValue = '';
      dialog.showModal();
      (input || (kind === 'alert' ? ok : (o.danger ? actions.firstChild : ok))).focus();
      if (input) input.select();
    });
  }


  /* ---- Copy to clipboard ------------------------------------------------ */

  var COPY_BUTTON = '[data-ui-copy], .ui-copy__button, .ui-codeblock__button';

  // The element whose text a copy button copies.
  function copySource(node) {
    var spec = node.getAttribute && node.getAttribute('data-ui-copy');
    if (spec && spec !== 'true' && spec !== '') {
      var named = null;
      try { named = doc.querySelector(spec); } catch (e) { named = null; }  // not a valid selector
      if (named) return named;
    }
    var field = node.closest && node.closest('.ui-copy');
    if (field && node.matches && node.matches(COPY_BUTTON)) return field.querySelector('.ui-copy__value') || field;
    var block = node.closest && node.closest('.ui-codeblock');
    if (block && node.matches && node.matches(COPY_BUTTON)) return block.querySelector('pre') || block;
    return node;
  }

  function textOf(source) {
    if (typeof source === 'string') return source;
    if (source && source.matches && source.matches('input, textarea, select')) return source.value;
    return source ? source.textContent : '';
  }

  // execCommand fallback for pages that are not a secure context (plain http on a
  // LAN address), where navigator.clipboard does not exist.
  function legacyCopy(text, node) {
    var area = el('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.setAttribute('aria-hidden', 'true');
    hide(area, true);
    var previous = doc.activeElement;
    layer(node).appendChild(area);  // inside an open modal, or it cannot be selected
    var ok = false;
    try {
      area.select();
      area.setSelectionRange(0, text.length);
      ok = !!doc.execCommand('copy');
    } catch (e) { ok = false; }
    area.remove();
    if (previous && typeof previous.focus === 'function') {
      try { previous.focus(); } catch (e) { /* element gone */ }
    }
    return ok;
  }

  function writeClipboard(text, node) {
    var nav = global.navigator;
    if (nav && nav.clipboard && typeof nav.clipboard.writeText === 'function' && global.isSecureContext !== false) {
      return nav.clipboard.writeText(text).then(function () { return true; }, function () { return legacyCopy(text, node); });
    }
    return Promise.resolve(legacyCopy(text, node));
  }

  // The text node that holds a button's word, so feedback swaps the word and leaves an
  // icon beside it alone; null for an icon-only button.
  function labelText(button) {
    var walker = doc.createTreeWalker(button, 4 /* NodeFilter.SHOW_TEXT */);
    var found = null;
    var node;
    while ((node = walker.nextNode())) {
      if (node.nodeValue.trim() && !(node.parentElement && node.parentElement.closest('svg'))) found = node;
    }
    return found;
  }

  function copyFeedback(button, ok) {
    if (!button || !button.matches || !button.matches('button, [role="button"]')) return;
    var word = ok ? t('copied', button) : t('copyFailed', button);
    var label = button.__uiCopyNode || labelText(button);
    if (label && button.__uiCopyLabel === undefined) {
      button.__uiCopyNode = label;
      button.__uiCopyLabel = label.nodeValue;
    }
    button.setAttribute('data-copied', ok ? 'true' : 'failed');
    if (label) label.nodeValue = word;
    announce(word, button);
    global.clearTimeout(button.__uiCopyTimer);
    button.__uiCopyTimer = global.setTimeout(function () {
      button.removeAttribute('data-copied');
      if (button.__uiCopyNode) button.__uiCopyNode.nodeValue = button.__uiCopyLabel;
      button.__uiCopyNode = undefined;
      button.__uiCopyLabel = undefined;
    }, 1800);
  }

  // copy(element | string): copies text, resolves true on success. For a copy
  // button, a .ui-copy or a .ui-codeblock it finds the text itself; an input or
  // textarea copies its value, any other element its text.
  function copy(target) {
    var button = target && target.matches && target.matches(COPY_BUTTON) ? target : null;
    if (!button && target && target.querySelector) button = target.querySelector(COPY_BUTTON);
    var source = typeof target === 'string' ? target : copySource(target);
    var text = textOf(source);
    return writeClipboard(text, button || (typeof target === 'string' ? null : target)).then(function (ok) {
      copyFeedback(button, ok);
      return ok;
    });
  }



  /* ---- Icons and emoji ---------------------------------------------------- */

  // icon name -> the emoji and symbols that stand for it (src/icons/icons.json; the
  // build fills this in).
  var ICONS = /*@icons*/{"plus":["\u2795","\uff0b","\u271a"],"x":["\u2715","\u00d7","\u2716","\u2717","\u2718","\u274e"],"check":["\u2713","\u2714","\u2611"],"pencil":["\u270f","\ud83d\udcdd","\u2712","\ud83d\udd8a","\ud83d\udd8b"],"trash":["\ud83d\uddd1"],"copy":["\u29c9"],"save":["\ud83d\udcbe","\ud83d\udcbf","\ud83d\udcc0"],"download":["\u2913"],"upload":["\ud83d\udce4","\u2912"],"refresh-cw":["\ud83d\udd04","\ud83d\udd03","\ud83d\udd01","\u21bb","\u27f3","\u21ba","\u27f2"],"shuffle":["\ud83d\udd00"],"undo-2":["\u238c","\u21b6"],"minus":["\u2796"],"redo-2":["\u21b7"],"scissors":["\u2702"],"crop":[],"combine":[],"lasso":[],"polygon":[],"columns":[],"reply":["\u21a9"],"search":["\ud83d\udd0d","\ud83d\udd0e"],"link":["\ud83d\udd17"],"unlink":[],"external-link":["\u2197","\u2b08"],"pin":["\ud83d\udccc","\ud83d\udccd"],"archive":["\ud83d\uddc3","\ud83d\udce6"],"tag":["\ud83c\udff7","\ud83d\udd16"],"flag":["\ud83d\udea9","\ud83c\udfc1","\ud83c\udff3","\ud83c\udff4"],"eraser":["\ud83e\uddf9","\ud83e\uddfd"],"eye":["\ud83d\udc41","\ud83d\udc40"],"eye-off":["\ud83d\ude48"],"sliders-horizontal":["\ud83c\udf9b","\ud83c\udf9a"],"user-plus":[],"list-checks":[],"menu":["\u2630","\u2261"],"ellipsis":["\u2026","\u22ef"],"ellipsis-vertical":["\u22ee"],"chevron-down":["\u25be","\u25bc","\u2304","\ud83d\udd3d"],"chevron-up":["\u25b4","\u25b2","\u2303","\ud83d\udd3c"],"chevron-right":["\u25b8","\u25b9","\u203a","\u276f"],"chevron-left":["\u25c2","\u25c0","\u25c3","\u2039","\u276e"],"arrow-left":["\u2190","\u2b05","\ud83d\udd19"],"arrow-right":["\u2192","\u27a1","\u27f6"],"arrow-up":["\u2191","\u2b06"],"arrow-down":["\u2193","\u2b07"],"arrow-up-down":["\u21c5","\u2195"],"grip-vertical":["\u283f","\u22ee\u22ee","\u28ff"],"list":[],"maximize-2":["\u26f6","\u2922"],"info":["\u2139","\u24d8","\ud83d\udca1"],"triangle-alert":["\u26a0","\u2757","\u2755","\u203c","\ud83d\udea8"],"circle-check":["\u2705","\ud83d\udfe2"],"circle-x":["\u274c","\ud83d\uded1","\ud83d\udd34"],"ban":["\ud83d\udeab","\u26d4"],"circle-question-mark":["\u2753","\u2754","\u2049","\ud83e\udd14"],"bell":["\ud83d\udd14","\ud83d\udce3","\ud83d\udce2"],"clock":["\u23f0","\u23f1","\u23f2","\u231a","\u231b","\u23f3","\ud83d\udd50","\ud83d\udd51","\ud83d\udd52","\ud83d\udd53","\ud83d\udd54","\ud83d\udd55","\ud83d\udd56","\ud83d\udd57","\ud83d\udd58","\ud83d\udd59","\ud83d\udd5a","\ud83d\udd5b"],"history":["\ud83d\udd70"],"activity":["\ud83e\ude7a","\ud83d\udc93"],"cloud-off":[],"settings":["\u2699","\ud83d\udd29"],"wrench":["\ud83d\udd27","\ud83d\udee0","\ud83d\udd28","\ud83e\uddf0"],"palette":["\ud83c\udfa8","\ud83d\udd8c"],"sun":["\u2600","\ud83c\udf1e","\ud83d\udd06","\ud83d\udd05"],"moon":["\ud83c\udf19","\ud83c\udf1b","\ud83c\udf1c","\u263e","\u263d"],"folder":["\ud83d\udcc1","\ud83d\udcc2","\ud83d\uddc2"],"file-text":["\ud83d\udcc4","\ud83d\udcc3","\ud83d\udcd1","\ud83d\udcdc","\ud83d\udcf0","\ud83d\udcd5"],"book-open":["\ud83d\udcd6","\ud83d\udcda","\ud83d\udcd8","\ud83d\udcd7","\ud83d\udcd9","\ud83d\udcd3","\ud83d\udcd4","\ud83d\udcd2"],"bookmark":[],"star":[],"git-branch":[],"clipboard-list":["\ud83d\udccb","\ud83d\udcbc","\ud83d\uddd2"],"paperclip":["\ud83d\udcce","\ud83d\udd87"],"image":["\ud83d\uddbc","\ud83c\udf9e"],"image-off":[],"camera":["\ud83d\udcf7","\ud83d\udcf8"],"message-circle":["\ud83d\udcac","\ud83d\udde8","\ud83d\udcad","\ud83d\uddef"],"messages-square":[],"mail":["\u2709","\ud83d\udce7","\ud83d\udce8","\ud83d\udce9","\ud83d\udcee"],"mail-open":[],"inbox":["\ud83d\udce5","\ud83d\udcec","\ud83d\udced","\ud83d\udceb","\ud83d\udcea"],"send":[],"chart-column":["\ud83d\udcca","\ud83d\udcc8","\ud83d\udcc9"],"puzzle":["\ud83e\udde9"],"code":[],"music":["\ud83c\udfb5","\ud83c\udfb6","\ud83c\udfbc"],"target":["\ud83c\udfaf"],"user":["\ud83d\udc64","\ud83e\uddd1","\ud83d\udc68","\ud83d\udc69","\ud83d\ude4b"],"users":["\ud83d\udc65","\ud83d\udc6a"],"bot":["\ud83e\udd16","\ud83d\udc7e"],"brain":["\ud83e\udde0"],"sparkles":["\u2728","\ud83c\udf1f","\ud83d\udcab","\u2b50"],"life-buoy":["\ud83d\udedf","\ud83c\udd98"],"lock":["\ud83d\udd12","\ud83d\udd10","\ud83d\udd0f"],"lock-open":["\ud83d\udd13"],"log-out":["\ud83d\udeaa"],"key":["\ud83d\udd11","\ud83d\udddd"],"shield":["\ud83d\udee1"],"shield-check":[],"shield-alert":[],"monitor":["\ud83d\udda5","\ud83d\udcbb","\ud83d\udcfa"],"smartphone":["\ud83d\udcf1","\ud83d\udcf2"],"terminal":["\u2328"],"cpu":[],"database":["\ud83d\uddc4","\ud83d\udee2"],"gauge":[],"power":["\u23fb","\u23fc","\u2b58"],"plug":["\ud83d\udd0c","\ud83d\udd0b"],"globe":["\ud83c\udf10","\ud83c\udf0d","\ud83c\udf0e","\ud83c\udf0f","\ud83d\uddfa"],"flask-conical":["\ud83e\uddea","\u2697","\ud83d\udd2c"],"zap":["\u26a1","\ud83d\udd25","\ud83d\ude80"],"play":["\u25b6","\u23ef","\u25ba"],"pause":["\u23f8"],"volume":["\ud83d\udd0a","\ud83d\udd09","\ud83d\udd08"],"volume-off":["\ud83d\udd07"],"square":["\u23f9","\u25a0","\u25fc","\u2b1b"],"mic":["\ud83c\udfa4","\ud83c\udf99"],"thumbs-up":["\ud83d\udc4d","\ud83d\udc4c"],"thumbs-down":["\ud83d\udc4e"]}/*@end-icons*/;
  var SVG = 'http://www.w3.org/2000/svg';
  var sprite = (script && script.getAttribute('data-icons')) || base + 'icons.svg';
  var byEmoji = {};
  Object.keys(ICONS).forEach(function (name) {
    ICONS[name].forEach(function (emoji) { byEmoji[emojiKey(emoji)] = name; });
  });


  function emojiKey(text) {
    return String(text).replace(/[︎️]|\uD83C[\uDFFB-\uDFFF]/g, '');
  }

  // iconFor('⚙️') -> 'settings'; null when no icon means it. A ZWJ sequence (🧑‍💻)
  // falls back to its first emoji.
  function iconFor(text) {
    var key = emojiKey(String(text == null ? '' : text).trim());
    var has = Object.prototype.hasOwnProperty;
    if (has.call(byEmoji, key)) return byEmoji[key];
    var first = key.split('‍')[0];
    return has.call(byEmoji, first) ? byEmoji[first] : null;
  }

  // <use> cannot reach a sprite on another origin (the CDN install), so that sprite
  // is fetched once and put in the page, its ids prefixed with ui-icon-.
  var crossOrigin = null;
  var inlined = null;
  function href(name) {
    if (crossOrigin === null) {
      // self.origin, not location.origin: an about:srcdoc frame shares its parent's origin.
      try { crossOrigin = new URL(sprite, doc.baseURI).origin !== (global.origin || global.location.origin); }
      catch (e) { crossOrigin = false; }
    }
    if (!crossOrigin) return sprite + '#' + name;
    if (!inlined && global.fetch) {
      inlined = global.fetch(sprite).then(function (r) { return r.ok ? r.text() : ''; }).then(function (text) {
        var parsed = new global.DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
        if (!parsed || parsed.nodeName !== 'svg') return;
        var symbols = parsed.querySelectorAll('symbol[id]');
        for (var i = 0; i < symbols.length; i++) symbols[i].id = 'ui-icon-' + symbols[i].id;
        var host = doc.importNode(parsed, true);
        host.setAttribute('aria-hidden', 'true');
        hide(host, false);
        (doc.body || doc.documentElement).appendChild(host);
      }).catch(function () {});
    }
    return '#ui-icon-' + name;
  }

  // icon('trash', { label: 'Delete', size: 'sm' }) -> <svg class="ui-icon"> that uses
  // the sprite. With no label it is decoration (aria-hidden); with one, an image.
  function icon(name, opts) {
    opts = opts || {};
    if (!Object.prototype.hasOwnProperty.call(ICONS, name) && global.console) {
      global.console.warn('UIComponents.icon: no icon named "' + name + '" (see ui-theme/icons.json)');
    }
    var svg = doc.createElementNS(SVG, 'svg');
    // A size of its own, for a page where the stylesheet is late or missing (an <svg> with
    // none is 300 by 150 px); .ui-icon and its sizes in the stylesheet override it.
    svg.setAttribute('width', '20');
    svg.setAttribute('height', '20');
    svg.setAttribute('class', 'ui-icon' + (opts.size ? ' ui-icon--' + opts.size : '') +
      (opts.className ? ' ' + opts.className : ''));
    if (opts.label) {
      svg.setAttribute('role', 'img');
      svg.setAttribute('aria-label', opts.label);
    } else {
      svg.setAttribute('aria-hidden', 'true');
    }
    var use = doc.createElementNS(SVG, 'use');
    use.setAttribute('href', href(name));
    svg.appendChild(use);
    return svg;
  }

  function icons() { return Object.keys(ICONS); }



  /* ---- Tooltips, roving focus, search, dialogs ----------------------------- */

  // Esc hides the tooltip under the pointer or on the focused element (WCAG 1.4.13)
  // until the pointer leaves it or focus moves on.
  doc.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    var hovered = doc.querySelectorAll('[data-ui-tooltip]:hover');
    var list = [].slice.call(hovered);
    var a = doc.activeElement;
    if (a && a.closest) { var f = a.closest('[data-ui-tooltip]'); if (f) list.push(f); }
    list.forEach(function (n) {
      if (n.hasAttribute('data-ui-tooltip-hidden')) return;
      n.setAttribute('data-ui-tooltip-hidden', '');
      var clear = function () {
        n.removeAttribute('data-ui-tooltip-hidden');
        n.removeEventListener('pointerleave', clear);
        n.removeEventListener('focusout', clear);
      };
      n.addEventListener('pointerleave', clear);
      n.addEventListener('focusout', clear);
    });
  }, true);

  // data-ui-roving on a toolbar, tablist or group: one tab stop, arrow keys between the
  // controls (reversed on a right-to-left page), Home and End.
  var ROVE_ITEM = 'button, a[href], [role="tab"], [role="radio"], input, [tabindex]';

  // The box's own controls: not those of another roving box inside it, and not the items of
  // a menu or popover that opens from it.
  function roveItems(box) {
    return [].slice.call(box.querySelectorAll(ROVE_ITEM)).filter(function (n) {
      var pop = n.closest('[popover]');
      return n.closest('[data-ui-roving]') === box && !(pop && pop !== box && box.contains(pop)) && usable(n);
    });
  }

  function rove(box, current) {
    var items = roveItems(box);
    if (!items.length) return;
    if (items.indexOf(current) < 0) {
      current = items.filter(function (n) {
        return n.getAttribute('aria-selected') === 'true' || n.getAttribute('aria-pressed') === 'true' ||
          (n.hasAttribute('aria-current') && n.getAttribute('aria-current') !== 'false');
      })[0] || items[0];
    }
    items.forEach(function (n) { n.tabIndex = n === current ? 0 : -1; });
  }

  doc.addEventListener('keydown', function (e) {
    var box = e.target && e.target.closest ? e.target.closest('[data-ui-roving]') : null;
    if (!box || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || (e.target.matches && e.target.matches('input:not([type=checkbox]):not([type=radio]), textarea, select'))) return;
    var items = roveItems(box);
    var i = items.indexOf(e.target);
    if (i < 0) return;
    var rtl = global.getComputedStyle(box).direction === 'rtl';
    var step = { ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1, ArrowDown: 1, ArrowUp: -1 }[e.key];
    var next = null;
    if (step) next = items[(i + step + items.length) % items.length];
    else if (e.key === 'Home') next = items[0];
    else if (e.key === 'End') next = items[items.length - 1];
    if (!next) return;
    e.preventDefault();
    rove(box, next);
    next.focus();
  });

  doc.addEventListener('focusin', function (e) {
    var box = e.target && e.target.closest ? e.target.closest('[data-ui-roving]') : null;
    if (box) rove(box, e.target);
  });

  doc.addEventListener('click', function (e) {
    var t0 = e.target && e.target.closest ? e.target : null;
    if (!t0) return;
    var clear = t0.closest('.ui-search__clear');
    if (clear) {
      var field = clear.parentNode && clear.parentNode.querySelector('input');
      if (field) { field.value = ''; fire(field, 'input'); fire(field, 'change'); field.focus(); }
      return;
    }
    var shut = t0.closest('.ui-dialog__close, .ui-dialog__handle');
    // The app may veto (preventDefault in its own click handler), and a submit button of a
    // method="dialog" form closes the dialog itself, with its value as the returnValue.
    var native = shut && shut.type === 'submit' && shut.form && shut.form.method === 'dialog';
    if (shut && !shut.__uiDragged && !e.defaultPrevented && !native) {
      var d = shut.closest('dialog');
      if (d && d.open) {
        if (typeof d.requestClose === 'function') d.requestClose(); else d.close();
      }
    }
    if (shut) shut.__uiDragged = false;
  });

  // Drag a sheet's handle down to close it. Pointer only; the handle is also a button.
  doc.addEventListener('pointerdown', function (e) {
    var handle = e.target && e.target.closest ? e.target.closest('.ui-dialog__handle') : null;
    var d = handle && handle.closest('dialog');
    if (!d || !d.open || e.button > 0) return;
    var y0 = e.clientY;
    var t0 = Date.now();
    var dy = 0;
    try { handle.setPointerCapture(e.pointerId); } catch (err) { /* old browser */ }
    d.setAttribute('data-dragging', '');
    function move(ev) {
      dy = Math.max(0, ev.clientY - y0);
      d.style.translate = '0 ' + dy + 'px';
    }
    function up() {
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', up);
      handle.removeEventListener('pointercancel', up);
      d.removeAttribute('data-dragging');
      d.style.translate = '';
      var fast = dy / Math.max(1, Date.now() - t0) > 0.5;
      handle.__uiDragged = dy > 8;
      if (dy > Math.min(120, d.offsetHeight / 3) || (fast && dy > 24)) {
        if (typeof d.requestClose === 'function') d.requestClose(); else d.close();
      }
    }
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', up);
    handle.addEventListener('pointercancel', up);
  });


  /* ---- Areas that scroll --------------------------------------------------- */

  // A table or a code block wider than its column scrolls sideways, and in some browsers only
  // a pointer can do it. While it overflows it is a named Tab stop, so the arrow keys scroll
  // it; when it fits again it is none. Markup that sets its own tabindex is left alone.
  var SCROLLERS = '.ui-table-wrap, .ui-codeblock pre';
  var sizes = null;
  var changes = null;
  var changed = [];

  function scrollStop(node) {
    var over = node.scrollWidth > node.clientWidth + 1 || node.scrollHeight > node.clientHeight + 1;
    if (over && !node.__uiScroll && !node.hasAttribute('tabindex')) {
      node.__uiScroll = [];
      var put = function (name, value) {
        if (node.hasAttribute(name)) return;
        node.setAttribute(name, value);
        node.__uiScroll.push(name);
      };
      put('tabindex', '0');
      if (!node.hasAttribute('aria-labelledby')) {
        var head = node.matches('pre') ? node.closest('.ui-codeblock').querySelector('.ui-codeblock__bar > :not(button)') : node.querySelector('caption');
        put('role', 'group');
        put('aria-label', (head && head.textContent.trim()) || t(node.matches('pre') ? 'code' : 'table', node));
      }
    } else if (!over && node.__uiScroll && node !== doc.activeElement) {
      node.__uiScroll.forEach(function (name) { node.removeAttribute(name); });
      node.__uiScroll = null;
    }
  }

  function watchScroll(node) {
    if (!global.ResizeObserver) return scrollStop(node);
    if (!sizes) {
      sizes = new global.ResizeObserver(function (entries) {
        entries.forEach(function (e) {
          var box = e.target.closest(SCROLLERS);
          if (box) scrollStop(box);
        });
      });
    }
    sizes.observe(node);  // calls back once at the start as well
    if (node.firstElementChild) sizes.observe(node.firstElementChild);
    // Code streamed or replaced later: the <code> inside is inline, so no size is reported.
    if (!node.matches('pre') || !global.MutationObserver) return;
    if (!changes) {
      changes = new global.MutationObserver(function (records) {
        if (!changed.length) global.requestAnimationFrame(function () { changed.splice(0).forEach(scrollStop); });
        records.forEach(function (r) {
          var at = r.target.nodeType === 1 ? r.target : r.target.parentElement;
          var box = at && at.closest(SCROLLERS);
          if (box && changed.indexOf(box) < 0) changed.push(box);
        });
      });
    }
    changes.observe(node, { childList: true, characterData: true, subtree: true });
  }

  /* ---- One bundle, one version ---------------------------------------------- */

  // A browser cache or a half-finished copy can pair this script with stylesheets of another
  // release, and the page then looks broken for no visible reason. Say so once, in the console.
  var VERSION = /*@version*/'2.5.0';
  function checkBundle() {
    if (!VERSION || !global.console || !global.getComputedStyle) return;
    var css = global.getComputedStyle(doc.documentElement);
    var bad = [];
    // A page may leave a stylesheet out on purpose: missing counts only for one it links.
    var linked = function (file) { return !!doc.querySelector('link[href*="/' + file + '"], link[href^="' + file + '"], link[href*="/ui-layered"]'); };
    var note = function (file, found, needed) {
      found = String(found || '').replace(/["'\s]/g, '');
      if (found ? found !== VERSION : needed) bad.push(file + (found ? ' is ' + found : ' is missing or older'));
    };
    if (global.UITheme) note('ui-theme.js', global.UITheme.version, true);
    note('ui-theme.css', css.getPropertyValue('--ui-file-theme'), linked('ui-theme.css'));
    note('ui-components.css', css.getPropertyValue('--ui-file-components'), linked('ui-components.css'));
    note('ui-theme-base.css', css.getPropertyValue('--ui-file-base'), false);
    if (bad.length) {
      global.console.warn('ThemeForge: ui-components.js is ' + VERSION + ' but ' + bad.join(', ') +
        '. Reload without the cache; if it stays, the ui-theme/ copy is incomplete (forgeui vendor --check, or update.py --verify).');
    }
    return bad;
  }

  // An optional part (parts/ui-<name>.js) says here which release it and its stylesheet are.
  var partFiles = {};
  function part(name, version, styled) {
    partFiles[name] = version;
    if (!version || !VERSION) return;
    var check = function () {
      var css = styled ? String(global.getComputedStyle(doc.documentElement).getPropertyValue('--ui-file-' + name)).replace(/["'\s]/g, '') : version;
      if (version === VERSION && css === version) return;
      global.console.warn('ThemeForge: ui-components.js is ' + VERSION + ' but part ' + name + ' is ' + version +
        (css === version ? '' : ' with ' + (css ? 'the stylesheet of ' + css : 'no ui-' + name + '.css')) + '. Copy the parts and the core together.');
    };
    if (doc.readyState === 'complete') check(); else global.addEventListener('load', check);
  }

  /* ---- For the parts and for apps ----------------------------------------- */

  // node(tag, props, ...children): builds an element without HTML strings, so text that came
  // from outside can never become markup. props: class, text, style (an object), on (an object
  // of listeners), and any attribute; true writes an empty attribute, false and null leave it out.
  var URLS = /^(?:href|src|action|formaction|xlink:href)$/i;
  function build(tag, props) {
    var n = doc.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      var v = props[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = String(v);
      else if (k === 'style') Object.keys(v).forEach(function (s) { if (s.indexOf('--') === 0) n.style.setProperty(s, v[s]); else n.style[s] = v[s]; });
      else if (k === 'on') Object.keys(v).forEach(function (e) { n.addEventListener(e, v[e]); });
      else if (/^on/i.test(k) || k.toLowerCase() === 'srcdoc') throw new Error('UIComponents.node: use on: { ... } for ' + k);
      else if (URLS.test(k) && !safeUrl(v)) return;
      else n.setAttribute(k, v === true ? '' : String(v));
    });
    (function add(list) {
      list.forEach(function (c) {
        if (Array.isArray(c)) add(c);
        else if (c !== null && c !== undefined && c !== false) n.appendChild(c.nodeType ? c : doc.createTextNode(String(c)));
      });
    })([].slice.call(arguments, 2));
    return n;
  }

  // An address a link or a picture may use: anything but one that runs script. The browser skips
  // control characters and blanks in the scheme, so they are taken out before looking.
  function safeUrl(url) {
    return !/^(?:javascript|vbscript|data:text\/html|data:application\/xhtml|data:image\/svg)/i.test(String(url).replace(/[\u0000-\u0020\u007f-\u009f]/g, ''));
  }

  // keep(key): a value kept in this browser as JSON. Every key of ThemeForge starts with "ui-",
  // so a "forget me on this device" button finds them all. Blocked storage behaves as empty.
  function keep(key) {
    return {
      get: function () { try { return JSON.parse(global.localStorage.getItem(key)); } catch (e) { return null; } },
      set: function (value) { try { global.localStorage.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; } },
      clear: function () { try { global.localStorage.removeItem(key); } catch (e) { /* blocked */ } }
    };
  }

  // wire(selector, fn): fn(element) for every match, now and each time init(root) runs. What a
  // part does with markup (data-ui-split and the like) goes through here; fn must be safe to
  // call twice on one element.
  var wired = [];
  var ready = false;
  function wireIn(root, w) {
    if (!root.querySelectorAll) return;
    if (root.matches && root.matches(w.selector)) w.fn(root);
    [].forEach.call(root.querySelectorAll(w.selector), w.fn);
  }
  function wire(selector, fn) {
    var w = { selector: selector, fn: function (n) { try { fn(n); } catch (e) { global.console.error('UIComponents: ' + selector, e); } } };
    wired.push(w);
    if (ready) wireIn(doc, w);
  }

  /* ---- Page wiring ------------------------------------------------------ */

  // init([root]): fills empty copy buttons with the word for "Copy", wires every
  // .ui-setting row (words that came from the table are re-translated when it
  // changes) and runs emojify() on every [data-ui-emoji="icon|text|color"] element.
  // Runs on DOMContentLoaded and after a locale loads; call it after adding such
  // markup later.
  function init(root) {
    root = root || doc;
    if (root === doc) ensureLive();
    var buttons = root.querySelectorAll ? root.querySelectorAll(COPY_BUTTON) : [];
    for (var i = 0; i < buttons.length; i++) {
      if (!buttons[i].hasAttribute('aria-label') || buttons[i].__uiWord) fill(buttons[i], 'copy');
    }
    if (!root.querySelectorAll) return;
    var closers = root.querySelectorAll('.ui-dialog__close, .ui-dialog__handle');
    for (var c = 0; c < closers.length; c++) {
      name(closers[c], 'close');
      var inDialogForm = closers[c].form && closers[c].form.method === 'dialog';
      if (!closers[c].hasAttribute('type') && !inDialogForm) closers[c].type = 'button';
    }
    var clears = root.querySelectorAll('.ui-search__clear');
    for (var q = 0; q < clears.length; q++) name(clears[q], 'clear');
    var boxes = root.querySelectorAll('[data-ui-roving]');
    for (var b = 0; b < boxes.length; b++) rove(boxes[b], null);
    var scrollers = [].slice.call(root.querySelectorAll(SCROLLERS));
    if (root.matches && root.matches(SCROLLERS)) scrollers.unshift(root);
    scrollers.forEach(watchScroll);
    if (root === doc) ready = true;
    wired.forEach(function (w) { wireIn(root, w); });
  }

  // One delegated handler, so copy buttons added later work too.
  doc.addEventListener('click', function (e) {
    var button = e.target && e.target.closest ? e.target.closest(COPY_BUTTON) : null;
    if (!button || button.disabled || button.getAttribute('data-ui-copy') === 'off') return;
    copy(button);
  });

  resetStrings();
  doc.documentElement.setAttribute('data-ui-js', '');  // the stylesheet shows the parts this file works
  var wanted = script && script.getAttribute('data-locale');
  // Without the address of this file (bundled, inlined, a module) locales/ would be looked for
  // beside the page, where the app's own language files may be: only when the app asks.
  follow = wanted === 'auto' || (!wanted && !!base);
  var start = function () {
    init(doc);
    // After the app's own scripts had their turn: a loadLocale() of theirs wins.
    global.setTimeout(followPage, 0);
  };
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', start);
  else start();
  if (follow && global.MutationObserver) {
    new global.MutationObserver(followPage).observe(doc.documentElement, { attributes: true, attributeFilter: ['lang'] });
  }
  if (!follow && wanted && wanted !== 'off') load(wanted, null, true);
  if (doc.readyState === 'complete') checkBundle();
  else global.addEventListener('load', checkBundle);

  global.UIComponents = {
    version: VERSION,
    checkBundle: checkBundle,
    confirm: function (arg) { return modal('confirm', arg); },
    alert: function (arg) { return modal('alert', arg); },
    prompt: function (arg) { return modal('prompt', arg); },
    icon: icon,
    iconFor: iconFor,
    icons: icons,
    copy: copy,
    announce: announce,
    part: part,
    parts: partFiles,
    layers: { push: pushLayer, closeAll: closeLayers, isOpen: layerOpen },
    init: init,
    wire: wire,
    node: build,
    safeUrl: safeUrl,
    keep: keep,
    t: t,
    strings: strings,
    setStrings: setStrings,
    resetStrings: resetStrings,
    loadLocale: loadLocale,
    locale: locale,
    formatNumber: formatNumber,
    formatDate: formatDate,
    fileSize: fileSize
  };
})(window);
