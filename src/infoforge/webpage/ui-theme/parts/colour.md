# colour

People make a theme from a colour of their own: dark and light, readable everywhere, kept on their device. Files: `ui-colour.js`,
`ui-colour.css`. Needs: core and `ui-theme.js`.

**With the part [themes](themes.md) there is nothing to do:** where both are loaded, the gallery has a card "Your own colour", and its settings
appear below the cards while it is chosen. `data-own="false"` on the gallery leaves the card out.

```html
<div data-ui-colour></div>                                 <!-- the settings alone, for a page of your own -->
```

```js
UIComponents.ownColour.make({ colour: '#c2410c' });        // make it, or change what is named; kept at once
UIComponents.ownColour.use('auto');                        // 'dark', 'light', or 'auto' with the system
UIComponents.ownColour.chosen();                           // which of the three, or null
UITheme.own(null);                                         // forget it; the app's default comes back
```

| What people set | Name in `make` | |
|---|---|---|
| Main colour | `colour` | the primary button as it is, where a label can be read on it |
| Second colour | `second` | for charts and small touches; `null` for one that goes with the first |
| Light or dark | `use()` | |
| Corners | `corners` | `sharp` `normal` `soft` |
| True black | `black` | the dark side on black, for OLED screens |

To `UITheme` it is two themes like any other, `own` and `own-light`, a pair that also stands in the drop-downs. The finished stylesheet is
kept (`ui-own-theme`), so `ui-theme.js` has it on the page before the first paint, and a page that does not load this part has it too. It is
no inline style: a strict Content-Security-Policy allows it.

**Only the colours:** `UIComponents.colourTheme('#c2410c', { name: 'Acme', second, black, corners })` returns the dark and the light theme with
all their tokens; `UIComponents.colourTheme.css(themes, '#c2410c')` is the stylesheet. It is what `python -m forgeui theme` writes, to
the letter; for the app's own brand use that command, not this part ([THEMES.md](https://github.com/LaserLloyd/ThemeForge/blob/main/docs/THEMES.md)).
