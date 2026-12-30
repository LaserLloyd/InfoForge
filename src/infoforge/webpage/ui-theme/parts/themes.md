# themes

Choosing a theme from small pictures. Files: `ui-themes.js`, `ui-themes.css`. Needs: core and `ui-theme.js`.

```html
<div data-ui-themes data-try></div>
```

```js
UIComponents.themes(host, { picture: 'page', try: true, onChoose: (slug) => {} });
```

Each card wears its own theme, so the theme's own colours draw the picture. The list, the choice and where it is remembered are `UITheme`'s:
a card for each theme in `data-themes` of the `ui-theme.js` tag, nothing to repeat here.

| Option | In HTML | Meaning | Default |
|---|---|---|---|
| `picture` | `data-picture` | what the cards show: `chat` (a list and a conversation), `page` (a bar, a card, controls), or a function that gets the theme and returns elements | `chat` |
| `try` | `data-try` | the page wears a theme while the pointer or the focus is on its card, and takes its own back when left without a choice | off |
| `system` | `data-system` | the card "Match system" | when there is a dark and a light theme |
| `more` | `data-more="paper,slate"` | the themes behind "More themes"; `false` for none | the opt-in ones |
| `own` | `data-own` | the card "Your own colour" | when the part [colour](colour.md) is loaded |
| `groups` | `data-groups` | dark and light under headings | off: a word on each card |
| `themes` | `data-themes` | only these, of those the app offers | all |
| `label` | `data-label` | the name of the group | "Theme" |
| `onChoose(slug)` | | after a choice; `'auto'` is the system. Any change at all: `UITheme.onChange` | |

Returns `{ node, update(), destroy() }`. The width of a card is `--ui-theme-card-w` (9.5rem).

**Day and night:** with "Match system" chosen, two drop-downs name the theme for the light and for the dark side.

**By keyboard** it is one radio group: arrows, Home and End choose as they go. With `try` they only show, Enter or Space chooses and Escape goes back.

**A picture of your own:** colours come from tokens, so the card shows them in its theme.

```js
UIComponents.themes(host, { picture: () => UIComponents.node('b', { class: 'my-sample', text: 'Aa' }) });
```

**From a script:** `UITheme.set('auto')` follows the system even where the app's default is a fixed theme, `UITheme.set('auto', { light: 'paper', dark: 'forest' })` with these two; `UITheme.chosen()` is `'auto'`
or a slug; `UITheme.preview(slug)` shows one without choosing it and `UITheme.preview()` goes back. Listeners of `onChange` get
`preview: true` meanwhile, so charts follow and nothing is saved.

**Do not** keep the choice yourself or put theme names in a list of your own: both go out of step.
