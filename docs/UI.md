# How the InfoForge page works

One page, the reader: it asks a question, lists the passages and shows the written answer.

| Change | Where |
|---|---|
| What is on the page, the Settings window | `src/infoforge/webpage/index.html` |
| What happens on a press, the results kept in the tab | `src/infoforge/webpage/app.js` |
| Layout; no colours of its own, a test refuses them | `src/infoforge/webpage/app.css` |
| Which addresses exist, the bar over an article, the page policy | `src/infoforge/web.py` |
| The themes in the list | `settings` in `forgeui.json` and the first `<script>` in `index.html`; a test compares them |

- `web.py` serves every script and stylesheet in `ui-theme/`. A new one needs only its tag in `index.html`.
- From ThemeForge's component script the page takes two pieces (`core` in `forgeui.json`): closing the Settings window by its cross or a press beside it, and copying.
- The page policy allows no inline script and nothing from another host.
- Text from articles, questions and models goes in as text, never as markup; a test refuses `innerHTML`.
- An article is its own page with InfoForge's bar on top, white in every theme, because archives bring their own colours.

Try it: `uv run infoforge web`, with `kiwix-serve` running. Test it: `uv run pytest -q tests/test_web.py`.

<!-- themeforge:start 2.6.2, generated: change ThemeForge, not this -->
## Shared parts in this repository

Copied from ThemeForge 2.6.2 into `src/infoforge/webpage/ui-theme/`. **Never edit files there.**

| Part | Use it for | Directions |
|---|---|---|
| core | themes, buttons, fields, lists, dialogs, menus, toasts, settings | `src/infoforge/webpage/ui-theme/parts/core.md` |
| themes | choosing a theme from small live pictures, matching the system, trying one on | `src/infoforge/webpage/ui-theme/parts/themes.md` |
| colour | a theme from one colour that people make for themselves, kept on the device; a card for it in the part themes | `src/infoforge/webpage/ui-theme/parts/colour.md` |
| comfort | settings for text size, line spacing, font, density, contrast and motion, on every page before it is drawn | `src/infoforge/webpage/ui-theme/parts/comfort.md` |
| pages | views and pages that slide or fade into each other, a row that grows into its page | `src/infoforge/webpage/ui-theme/parts/pages.md` |

This app carries only these files of core: `ui-theme.js`, `ui-theme-base.css`, `ui-components.css`, `ui-theme.css`, `ui-components.js`, `icons.svg`.

Its `ui-components.js` holds the base, `copy`, `dialogs`, `fields`, `settings`, `toasts` and no more: name others under `core` in `forgeui.json`.

- Read the one page above that you need, never the scripts and stylesheets themselves.
- Something else needed? `src/infoforge/webpage/ui-theme/parts/index.md` lists every part; add its name to `parts` in `forgeui.json`.
- Colours, sizes and order on the page: only the `var(--...)` names in `core.md`.
- Wrong in a shared part? Fix it in ThemeForge, then refresh. Needed only here? This app's own files.
- `python scripts/themeforge/check.py`: finds a copied file that was edited, is missing or is out of date.
- Update: `python -m forgeui refresh <this folder>` from a ThemeForge checkout or the installed package. Undo: revert that one commit. `forgeui.lock.json` says what is here.
<!-- themeforge:end -->
