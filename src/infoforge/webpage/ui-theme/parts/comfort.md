# comfort

What a person needs to read well, set once for the whole app: size of the text, space between lines, font, density, contrast, motion.
Files: `ui-comfort.js`, `ui-comfort.css`. Needs: core and `ui-theme.js`.

```html
<div data-ui-comfort></div>                                          <!-- every setting, with a few lines to see it on -->
<div class="ui-settings" data-ui-comfort="text,motion"></div>        <!-- two of them, as rows of your own group -->
```

The settings work without this part: `ui-theme.js` keeps them and puts them on `<html>` before the first paint. The part is the page for them.

| Name | Values besides `auto` | On `<html>` | What it does |
|---|---|---|---|
| `text` | `small` `large` `larger` `largest` | `data-text-size` | 87.5, 112.5, 125, 150 % of everything in rem |
| `lines` | `tight` `wide` `wider` | `data-line-spacing` | the `--lh-*` tokens and message text |
| `font` | `easy` `system` `serif` `dyslexic` | `data-font` | fonts the device has; `easy` is wide and open, with more space between letters; `dyslexic` is OpenDyslexic, offered where the device has it |
| `density` | `compact` `comfortable` `spacious` | `data-density`, `data-spacing` | heights of controls and the `--space-*` tokens |
| `contrast` | `more` `standard` | `data-contrast` | stronger lines, quiet text less quiet |
| `motion` | `reduce` `full` | `data-motion` | less, or all of it against the system's setting |
| `transparency` | `reduce` | `data-transparency` | solid panels |

`auto` means as the app and the system have it: an app that writes `<html data-density="compact">` keeps that until the person chooses.

```js
UITheme.comfort();                        // { text: 'auto', density: 'auto', ... }
UITheme.comfort({ text: 'large' });       // changes that one and keeps it; comfort(null) forgets all
document.addEventListener('ui-comfort-change', (e) => redraw(e.detail));      // from another tab too
if (!UIComponents.still()) element.animate(...);                              // is motion wanted?
```

**An app with switches of its own** calls `UITheme.comfort({ ... })` from them, and has the old choices taken over once:

```html
<script src="ui-theme/ui-theme.js" data-comfort-from="text:myapp-size,motion:myapp-motion"></script>
```

Values with the names above are taken, any other counts as `auto`. The new key is `ui-comfort` (`data-comfort-key`).

| Option of `comfort(host, options)` | In HTML | Default |
|---|---|---|
| `only` | `data-ui-comfort="text,lines"` | all, in the order of the page |
| `sample` | `data-sample="false"` | the lines to try it on |
| `reset` | `data-reset="false"` | the button "Back to standard" |
| `onChange(now)` | | |

**What the app has to do:** write sizes of text in `rem` or `--fs-*`, distances in `--space-*`, durations in `--dur-*`. What is in `px` stays as it is.

Android has no wide, open font of its own, so there `easy` is the spacing alone. People who installed Atkinson Hyperlegible get it.
