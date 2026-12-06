# 0038: A tag that is not a primitive asks `ui/Button` for the look

## Context

Every clickable thing in the app is `ui/Button` or `ui/RouterLink`
([docs/ui.md](../ui.md#controls)), and a variant owns its whole state set:
hover, active, disabled, focus. Three controls cannot be either component:

- Job detail's Apply leaves for the employer's own page and saves the role on
  the way, so it needs an anchor's address, new tab and middle click. A
  `<button>` would lose all three; `ui/RouterLink` moves inside the app; and
  `ui/ExternalLink` is the text `link` rank, with its own glyph and no click of
  its own.
- The company register's careers glyph is the same shape at the icon rank.
- The duplicate ledger's link to a role is `patterns/jobs/JobLinkRow`, which
  must stay an anchor: it intercepts a plain click to open the posting over the
  queue, and leaves a modified click to the browser.

Each of the three wore the primitive's class vocabulary spelled out by hand
(`ui-btn ui-btn-primary ui-btn-md`). That is the paint without the component
that owns its states, and `design/button-paint.test.ts` could not see it: the
scan read the class value of `Button` and `RouterLink` only, so a raw `<a>` or
`<button>` in the primitive's clothes went unread.

## Decision

- **The vocabulary has one author.** `buttonClasses(variant, size, className)`
  in `ui/Button` is the only way a tag outside `src/ui/` takes a button's look.
  A tag that spells `ui-btn` with a variant or size out by hand fails the gate.
- **The gate reads any tag.** `classesOnButtons` treats `Button`,
  `RouterLink` and any other tag it can see wearing that vocabulary as a
  button, so the classes those tags also wear come under the paint rule, and a
  class value it cannot follow is reported as it is for a primitive. A tag
  whose class value cannot be read is not claimed: the reading has to see the
  vocabulary.
- **The modifier classes are not the vocabulary.** `ui-btn-strong`,
  `ui-btn-quiet`, `ui-btn-bar`, `ui-btn-tile`, `ui-btn-tick` and
  `ui-btn-square` are recipes of their own with their own sheets in `ui/`, worn
  on top of a variant, and a screen names them freely.
- **`src/ui/` is exempt.** The primitives write the names; that is what
  `ui/ExternalLink` does with the `link` rank.

## Consequences

- The three controls keep their element, their look and their destination; only
  where the class list comes from changed.
- A new variant or a change to one reaches every tag that wears it, including
  the ones that are not components.
- `design/button-paint.test.ts` holds the scan: a raw element wearing
  `ui-btn ui-btn-primary` is named, a `ui-btn-quiet` recipe is not, and
  `buttonClasses()` is read as the primitive handing the look over.

## Alternatives considered

- **Make Apply a `Button`.** It is the posting's leading action and it leaves
  the app: a `<button>` cannot be opened in a new tab, has no address in the
  status bar, and would need a hand-rolled `window.open`.
- **Give `ui/ExternalLink` variants and sizes.** It appends its own `external`
  glyph and takes no click of its own. The careers glyph is an icon-only
  control whose content is that glyph, and Apply draws the glyph at its own
  size after the words, so both would have to make the primitive's one promise
  optional.
- **Widen the gate to every `ui-btn*` name.** Around ninety screens name a
  modifier recipe, which is the supported way to vary a variant. Reading those
  as the primitive's paint would fail the whole app and say nothing true.
