# 0032: The side bar is the person's to fill and order

## Context

The side bar lists the places of the app. Not every person uses every place:
some never open Insights, some work the Duplicates queue every day, some want
Settings out of sight. A fixed list, with a few places that could be hidden
from Settings, made the person live with the app's choice of what matters and
in which order, and left the switches far from the side bar they change.

## Decision

Every entry of the side bar, the light and dark switch included, is the
person's to list or not and to place, in either of the side bar's two groups:

- The entries are one catalog, `MENU` in `navigation.ts`: each names its place,
  its group, whether a new install lists it, and its panel on the Features
  page. A new install lists the daily work (Radar, Top picks, the Pipeline)
  and the foot group; the research places (Insights, Companies) and the
  upkeep places (Duplicates, Notifications) start unlisted.
- Each entry's switch is a view choice, `sidebar.<id>`, and the order of both
  groups is one more, `sidebar.order` (`{ top: [...], foot: [...] }`), kept as
  every view choice is (decision 0027). An entry the saved order does not name
  joins the end of its own group, so an entry a later version adds needs no
  migration.
- Off means off the side bar only. The place keeps working and opens from its
  row on the Features page, from the palette and from every link to it.
- Features (`/features`) is not an entry: it is always listed, last in the top
  group under a short rule, and cannot be switched off or moved, so the way
  back to every place is always on screen. With nothing else listed, a launch
  opens on Features.
- Entries move in an arrange mode the Features page opens: by dragging in the
  side bar, or by focusing an entry and pressing the up or down arrow. Outside
  the mode a press on an entry opens it, as always.
- An entry a version adds declares itself new in the catalog (`isNew`). It
  wears a New tag on the Features page until the person opens or switches it,
  and Features wears a dot until the page is opened (`sidebar.new-opened`,
  `sidebar.new-seen`).

## Consequences

- The side bar is the same in any browser and after site data is cleared.
- The three switches that were in Settings › Preferences keep their names, so
  answers saved before still apply; the switches themselves now live only on
  the Features page.
- The store names every entry (`settings_store.SIDE_BAR_ENTRIES`): a new entry
  is a line there and in `MENU`, with a text and a drawing for its row.
- `hooks/sideBar.test.ts` holds the reading of set and order,
  `shell/NavRail.test.tsx` the side bar and the arrow keys,
  `shell/NavRail.new.test.tsx` the New mark, `features/menu/` the page and
  its writes,
  `tests/ux/features.spec.ts` the drag, the launch with nothing listed and the
  shake, and `tests/test_view_choices.py` the stored forms.

## Alternatives considered

- **Drag at any time, no mode.** Less to learn, but nothing tells the person
  the entries move, a press that wanders becomes a drag, and it offers no path
  without dragging.
- **One list with a divider for the two groups.** Simpler to store, but a
  divider id inside the list is a value every reader must know to skip.
- **Unlisted places closed altogether.** Taking a place off the side bar would
  then also take its links away elsewhere, which the person did not ask for.
