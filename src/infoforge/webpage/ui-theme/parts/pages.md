# pages

Views and pages that slide or fade into each other, and a row that grows into its page. Files: `ui-pages.js`, `ui-pages.css`. Needs: core.
Try it: `specimen/pages.html`.

## Views of one page

```js
UIComponents.transition(() => { show('job'); scrollTo(0, 0); }, { type: 'forward' });
UIComponents.transition(() => show('job'), { type: 'forward', shared: [row, () => page.querySelector('.head')] });
UIComponents.transition(() => show('job'), { shared: { picture: [thumb, () => big], title: [name, () => heading] } });
```

| Option | Meaning | Default |
|---|---|---|
| `type` | `forward`, `back`, `fade`; right to left turns the direction round | the way of the Back or Forward button while the page answers `popstate`, else `fade` |
| `shared` | what becomes what: `[before, after]`, one element that is on both sides, or several by name; a function is asked after the change. `picture` fills its box, everything else keeps its size | |
| `within` | the part of the page that moves; the rest stands still | the element with `data-ui-view` (without a value) |

Returns `{ changed, finished, skip() }`: `changed` is what your function returned (it may be async), once it has run. **It runs a moment later**, when the
browser has its picture of the old view, so wait for `changed` before you use the new one. A second call finishes the first.

## From page to page

Load `ui-pages.css` on both pages; that is all. A link goes forward, the Back button goes back.

```html
<main data-ui-view>…</main>                                        <!-- only this moves; header and side bar stand still -->
<a href="/jobs" data-ui-going="back">All jobs</a>                  <!-- a link that leads back -->
<a href="/jobs/12"><img data-ui-shared="picture" …> Job 12</a>     <!-- in the list -->
<img data-ui-shared="picture" …>                                   <!-- on the page of job 12 -->
```

In a list only the row whose link leads to the other page takes part, on the way there and on the way back. The shared element has to be in the
HTML near the top, or be made by a script that runs before the first paint: one that comes later is not found, and the page slides without it.

## Like an app on the phone

`<html data-ui-slide="full">`: on a narrow screen the next view comes in over the whole width, on top of the one before it, and leaves
the same way. On a wide screen nothing is different.

## What is taken care of

Less motion, from the system or the person's own setting: a plain change. A browser without view transitions: the same. Durations and curves are the
tokens; the distance is `--ui-page-shift` (32px, on a phone 22vw). What is pressed meanwhile reaches the page.

**Do not** use it for a menu, a dialog or a list that updates: the whole page is held still for the time of the change.
