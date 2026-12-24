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
- The page takes ThemeForge's look but not its component script (104 KB): it needs three small things from it, and `app.js` has them (Saved, a press beside the window closes it, close button).
- The page policy allows no inline script and nothing from another host.
- Text from articles, questions and models goes in as text, never as markup; a test refuses `innerHTML`.
- An article is its own page with InfoForge's bar on top, white in every theme, because archives bring their own colours.

Try it: `uv run infoforge web`, with `kiwix-serve` running. Test it: `uv run pytest -q tests/test_web.py`.
