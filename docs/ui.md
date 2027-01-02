# UI system

How the dashboard looks and behaves. Read it before you add a screen, a
control, a stylesheet or a piece of chrome text. Almost every rule is enforced
by a test named beside it, and a failing gate says what to use instead.
Wording is a separate system: [copy.md](copy.md).

## Native launcher updates

The About tab's Updates group opens with a status row: the check result as its title
(checking, up to date, a version ready, couldn't check, or not checked yet), the last
successful check time under it, and Check now beside it in every state. The
automatic-check and update-window switches follow. The manual action works with automatic
checks off and leaves that choice unchanged. Show an up-to-date result only
after a successful check; an unchecked state must not imply success.

The login page and preferences use the same automatic-check toggle, initially on. The
toggle remains visible after a change; no separate question or pair of choice
buttons is needed. A routine update setting does not need a paragraph, privacy
disclosure, provider name or network details,
including in an expandable section. Those facts belong in [SECURITY.md](../SECURITY.md).
Add supporting text only when it helps the person choose an action or resolve
the current state. Keep unrelated setup controls outside the update group.

A release an automatic check finds opens the update window in the middle of the screen:
the version and its release date, one fixed line ("This update includes improvements and
bug fixes."), What's new, Later and Update. It floats above other windows without taking
focus or the keyboard, so typing elsewhere carries on, and its buttons answer the first
click. Update keeps it open through the download, a failure or the restart, since the
person it is for may never open the panel. A release's Before you update notice shows on
the window itself, so Update needs no Read first step there. Later hides that version's
window for three days; after the third Later only the menu-bar badge carries it, and a
newer version starts again. A release marked important says instead "This update includes
important improvements and fixes, and is recommended for all users." and comes back a day
after each Later, however many there were; like any other, it installs only when the
person presses Update.
Check now never opens the window; its answer is the status row.
The window waits while setup is open or unfinished and while an update runs, and About's
update-window switch turns it off. A source checkout gets no window: its offer stays in the
banner and the badge. Updates never use a macOS notification.

An offer and every step of an update (download, check, failure, and the result
on the next open) share one banner above the tabs, on every tab including About;
it never moves into a tab. A newer offer replaces the last update's result in it.
Update is the only press: a verified update restarts
the app at once, even during a scan. The one exception is a release whose signed
metadata carries a "Before you update" notice: its offer says Read first and its date,
and opens the notes with the notice above them and Update below. The notice comes
only from the signed metadata; a heading of the same words in the release notes,
which are not signed, is shown as ordinary notes. The progress line carries the download's
progress; hovering it shows the megabytes, so the title keeps the room for the
version. A failure offers Retry. A download that is not the signed release, including an
image of another size than the signed one, is a failed check, never a server
that did not answer. The exception to Retry is a version signed with an Apple
Developer ID the installed app does not accept yet: its banner says the version
is signed differently and offers the release page instead, because only a
download by hand can install it.

The menu bar shows the product's light as a template image, with a mark of its own for
each state (`LauncherModel.light`,
[0070](decisions/0070-a-small-light-with-a-lantern-is-the-icon.md)). He is one solid shape
with his eyes cut out, as tall as the square and without his lantern, so he is as easy to see
as the icons beside him. He keeps his size and his place at the left edge; signs stand to his right:

| The app knows | Mark |
|---|---|
| Ready | Calm |
| Starting, recovering, scanning, updating, before the first answer | Looking: his eyes turn to three short rays by his tip |
| Paused, waiting or queued | Asleep: lower, eyes closed, a Z over him |
| A hold that needs the person, an engine that stopped, failed or does not answer | Needs you: an exclamation mark beside it |

What needs the person outranks a scan that runs, and a scan outranks what waits behind it.
New roles light nothing. The mark changes through one or two pictures on the way, a tenth of a
second each, and then rests; it never keeps moving, and under Reduce Motion it changes at once.
The accessibility label says the state in words. The icon has no tooltip: macOS can leave a
status item's tooltip on the desktop when the item sits in a collapsed menu bar, and a scan
changes the state all through. At rest, an update the person can install adds a download arrow
beside him, and the label adds its version; the other marks carry no arrow.

The panel header is the light alone, in colour, without the product name, and shows the same
state (`LightView`): it looks about while a scan runs, sleeps while scans wait, wakes and lies
down in between, and stands still when it needs the person. It plays nothing while its window
is closed, and holds one frame under Reduce Motion. It stands on the window itself, with
nothing around it but its glow; a light window adds a soft shadow under it. It is on every tab,
so no tab shows the app's icon as well: About's first card is the name and the version.
When the menu-bar item cannot be seen (off screen, or behind the camera housing of a notched
display), the panel opens as a window instead of a popover. The window keeps the panel's width and a fixed height, and scrolls. The popover
closes on a click anywhere outside it, the menu bar included, as the system's own menu-bar
panels do.

Opening the running app again (from Applications, Spotlight or the Dock) brings
forward a window that is already open. Otherwise it opens the Radar in the browser
when the engine answers and the panel has nothing to say first: no hold that needs
attention, no engine starting, stopped or needing attention, and no update running
or reporting its result. In every other case, and when the Radar does not open,
the panel opens as a window. Until setup completes, it opens setup.

The Scan tab draws the scan picture while the engine is healthy and has a scan
to show: the companies in flight with their clocks, or the last scan's facts, the
tank of roles found, and one schedule line. Company names and the last scan's
facts start on the card's left edge, with the progress line and the schedule line;
their channels leave from one column of dots. The tank's figure is every role the
scan has found so far, so it never drops as a company finishes; under it, the roles
from finished companies while others are still read. A scan goes on after its last company
is read, and the picture names that step with the Radar's words: Adding the last
roles, then Finishing up, with the companies scanned, the roles found and those
still to add, and the scan's clock in place of a percent that has reached 100. A hold, an engine update or an engine
without scan data keeps the status card, which says why. Companies needing
attention are the Radar's to show: the panel neither lists nor marks them. Stopping
lasts only while the stop request is in flight, because the engine ends the run
inside that request. With Reduce Motion the dots stay still; clocks and counts
still change.

Scans run on their own, so the roles they find are what the panel is for. Open
Radar is the Scan tab's one gold action; Scan now or Stop scan and Pause sit
below it, quiet, side by side. A stopped engine is the exception: restarting it
takes the gold place, and Open Radar waits for an engine that answers. When
another program holds the engine's port and a free port is nearby, Use port N
takes the gold place instead, with Restart quiet beside it; the title names the
port and the message names the program holding it. Once setup is complete, a
line says the data moves with Radar and the browser's theme, language and saved
filters start fresh at the new address. With no free port nearby, Restart stays
gold. Settings shows the port Radar opens at and lets the person
choose another. The footer holds Quit alone. A last scan with new roles makes its new-roles count a
link that opens the Radar on New (`/?lens=new`); with none, the count is plain.

First open uses Welcome, Get ready, At login and Ready. Placement guidance is a
separate window before setup when the app is outside Applications. Get ready
shows actual database, model and service progress, including downloaded bytes,
verification, offline waiting and actionable failures. The light stands beside the heading:
asleep until the first part is done, looking about while the rest goes on, and glad once when
everything is there. While only the model waits for a connection it rests without being glad. A port or database another
program holds stops it with the panel's message, which names that program, and a
held port offers Use port N in the gold place. Continue becomes available
when the database and service are usable, even while the model waits offline.
Nothing runs before Continue on Welcome: the engine, and with it the first scan,
starts when the person continues in a copy inside Applications, and at every open
after that. Closing an earlier page saves the step and
leaves preparation running. Until setup completes, the menu-bar item opens the
panel with a Finish setup card that resumes that step; while the engine still
waits for Welcome, the card is all the Scan tab shows. Quit stops owned
preparation.

At login proposes opening at login, initially on. Registration happens only on
an explicit switch change or Continue on that page. Closing setup and background
completion do not change login items. A copy that has never registered reads as
off, not unavailable: macOS reports it as not found until the first registration.
Show the actual approval state and an inline System Settings action when approval
is needed. Automatic
update checks start on and share the same choice as Settings.
Notifications start on too. The switch asks nothing by itself: macOS shows its question
when the person continues past the page with the switch on, and setup goes on beside it.

## Mac notifications

The Mac app shows the engine's desktop alerts under its own name and icon: a new top
pick, Top picks checks that fell behind, a scan problem, a finished re-ranking. A click on
one new pick opens that role; several, or checks that fell behind, open Top picks; any other
alert opens the app as opening it again does. A click while the engine starts shows the panel, and the page opens
once the engine runs. The same news replaces its earlier notification.

macOS's permission is asked for once: in setup, or when the person turns Notifications on
in the panel's Settings. A person whose setup never asked meets the question when Top picks
is on or the first alert arrives, and that alert waits for the answer, in its file. macOS's question
leaves the screen on its own, so until the person answers, setup and the Settings row say
that macOS is waiting and where to find the question. When macOS refuses,
the Settings row says so and opens System Settings. A source install has no such row: its
engine was not started by the app and shows no notifications
([decision 0067](decisions/0067-the-app-shows-its-own-notifications.md)).

Ready is a concise completion page with Open Radar as the primary action and
Not now as the quiet secondary action. Omit repeated checklists, optional settings,
restart and navigation controls. Open Radar verifies the current connection again,
saves valid setup and hands off to the browser. A browser failure keeps setup
complete and offers another attempt in the same window. Not now or closing a
valid Ready page completes setup without opening the browser. Completion does
not reopen the status panel over the browser.

## Windows notification area

The Windows app is a companion by the clock, shaped by Microsoft's guidance for a background
task with no window of its own: an icon, a flyout, a menu, and windows only for detail. It has no
main window and no taskbar button. Closing a window never quits; Quit does, stops the engine, and
leaves the app running if the engine did not stop, with the reason in Settings. One copy runs per
data folder: starting it again, from Start or anywhere else, hands the start to the running copy.

**The icon.** One icon for the app's life: the light
([0070](decisions/0070-a-small-light-with-a-lantern-is-the-icon.md)), solid and without his lantern as
in the Mac menu bar, in one ink. His shape, never a colour, carries the state: calm when ready;
looking at three short rays while scanning or starting; asleep, lower, with a Z, while paused or
waiting; and calm with a sign to his right when something needs the person (an exclamation mark),
the engine has stopped (a cross) or an update is offered (an arrow down). The arrow shows only while nothing else does. A wait that
ends by itself sleeps rather than asks; careers sites that are switched off stay off until somebody
switches them on, so that wait shows the exclamation mark. Each state ships as an .ico per taskbar
theme with frames for 16, 20, 24, 28, 32, 40 and 48 pixels: he is drawn at four of them, and the
other three repeat a drawing on whole pixels. The frame for the notification area's size is taken, never a scaled one; the
icon follows the taskbar's theme and scale as they change, and a contrast theme takes the set
whose ink stands out on its window colour. The
icon's name, which screen readers read, gives the product and the state on one line within the
shell's 127 characters, with a scan's percent; the shell is never asked to draw it as a tooltip,
so no box stays over the desktop while a scan runs. A click or Enter opens the flyout, a second click closes it; a double-click runs the
default command; a right click or Shift+F10 opens the menu. When the notification area refuses the
icon, as it can at sign-in while Explorer starts or after Explorer restarts, the flyout opens as a
framed window that stays open and whose close button quits; the icon is tried again for a minute and
whenever Explorer creates its taskbar, and once it is there the flyout goes back to it.

**Surfaces.** The flyout, Settings and setup are solid and neutral, never tinted by the wallpaper. A
framed window's title bar is one step darker than its body, cards sit inset from the body without
outlines. A framed window keeps the edge Windows gives every app; the flyout, which has no title
bar, draws its edge in the dividers' tone. Gold is the accent: the primary button, switches that are
on, links and accent text, and the tint of a notice that must not be missed.

**The flyout.** A borderless window next to the point Windows reports for the icon, a margin off
the taskbar on whichever edge it is, inside that display's work area; it closes on Esc or when
focus leaves it, but not for its own pause menu. It keeps three parts in every state, and a state
changes their words, never their places. The summary is a title (the scan and its percent with a
progress bar, the last scan, a pause and its end, a hold, or Scanning has stopped) and at most three
lines: roles found so far and the first three companies being read with a count of the rest, or
companies scanned with the new-roles count as a link to New, and the schedule line. The tasks are Open
Radar, the one gold action, then Scan now or Stop scan and Pause or Resume; a stopped engine puts
Restart in the gold place and Details, which opens Settings, beside it. An engine on its way keeps
Open Radar off with the reason as its tooltip. The one link is the Settings gear. A request's
outcome shows as a line until the flyout is next opened. Every target is at least 40 by 40, for
touch. While another program holds the port the engine is waiting for, the title says so, a line
says what to do, the icon shows needs attention, and Open Radar stays off. Before setup finishes the icon opens setup, and the flyout never shows a setup card.
Without an icon the flyout keeps a frame and stays open, and closing it quits.

**The menu.** Windows' order for tray menus: the default command first and bold, the scan's tasks,
Pause scans with its durations in a submenu, Settings, and Quit RoleBand last. A pause shows as
Pause scans checked, whose submenu offers Resume scans alone, since a pause can only be lifted.
Items that don't apply are left out, never greyed: a stopped engine's menu is Settings (bold),
Restart scanning and Quit; before the engine first answers, and while another program holds its
port, it is Settings and Quit, Settings bold in the second case; otherwise, before setup finishes,
it leads with Finish setup. The default command, run by the bold item, a double-click and a second start, is
Settings while another program holds the port the engine is waiting for, whether or not setup has
finished; otherwise setup while setup is unfinished, Settings while scanning has stopped, and
otherwise the Radar, which an engine still starting opens once it answers. A launch from Start, before the
engine has started, opens the Radar once it answers, or Settings if it stops with a reason; a launch
by the startup task opens quietly.

**Settings.** A resizable window, from the gear, the menu or Details. A problem leads when
there is one: Scanning has stopped with Restart, Open logs folder and the engine's last lines, or an
update the previous run could not finish with Undo the update in the gold place, Update to a newer
release beside it when one is offered, and no Restart, since a failed update keeps the engine closed
until it is undone or replaced; such an update opens Settings by itself. Another program holding
the engine's port is a problem too, and not a stop: the engine waits and scans once that program
lets go. Its title names the port, its message what to do, a free port offered as Use port in the
gold place when one is found, and a Port number field with Use this port; no Restart. Each new such
conflict opens Settings by itself. Setup holding the engine at Welcome is not a stop, so it shows no problem and no Restart.
Updates follow the rules at the top of this page in one card: the status as its title, the version
and the last check the feed answered as its caption, Check for updates, and the automatic choice,
labelled with its pinned English words in every language and recording them with their language; it
reads `update status`, which asks nothing of the network, and a build without a release identity
says it doesn't update itself and offers neither. The Update window switch below it turns off the
window an automatic check opens. On this PC holds Start with Windows as Windows has
it: a task turned off in Startup apps says so with a link there, one set by policy shows the
policy's value and cannot be changed, and a copy without a package has no startup task and no row.
It also names the port Radar opens on, with Change: a Port number field, Use this port and Cancel,
and the line that the data moves with it while the browser's theme, language and saved filters start
fresh; Back to the copy's own default port (8010, or 8120 for the Microsoft Store copy) is offered when it is elsewhere. The engine keeps its port until the new one
is accepted, with a progress ring meanwhile, and the caption reads the new port once it is. A port in
use says so and, when a free port follows it, puts that port in the field; a move that could not finish says Couldn't
move. The card is absent while another program holds the port the engine waits for, since the problem
offers the port then.
In your browser opens Scan times and All settings. About names where the scan history is kept, that
uninstalling keeps it, and opens it in File Explorer, with the version, the licence and the logs
folder.

**Updating.** An offer puts Update, the gold press, beside Check for updates. While scanning runs it
is also a gold-tinted banner under the flyout's summary, with a download glyph, the version and its
own Update, so it cannot pass unnoticed; the idle icon's badge marks it and its name says it; and the menu adds Update
to the version, in its own group before Settings. A release an automatic check finds also opens the
update window in the middle of the primary display, with the Mac's words and rules: the version, the
fixed line, What's new (the release's page), Later and Update. It stays above other windows without
taking focus or a click's activation, and has no close button: Later is its way out. It follows the
download, Windows' install or a failure with Try again, as the card does. Later hides that version for
three days and after the third only the badge carries it; a release marked important says it is recommended
and comes back a day after each Later, however many. Check for updates never opens it, it waits
while setup is open or unfinished and while an update or Undo runs, and Settings' switch turns it off.
Update is the only press: the card and the banner
follow the download, with how much has arrived of how much and Cancel, which keeps what arrived
for the next Update. Update and Cancel take each other's place, and focus moves with them; a press
whose button goes with nothing in its place leaves focus on the next control, never on nothing. A
download does not hold the engine: under a stopped engine's summary the banner
keeps its Cancel and Restart stays. A lost connection pauses it: Download paused, resumes once you're online,
and it tries again by itself when Windows reports a network change, else at growing intervals.
Without room for the download and its install, nothing is fetched: Not enough space, with what
it needs and Try again. Then the switch: Installing the version with Windows' own percentage while the
app stays open, then Restarting to update when Windows closes it and opens the verified version,
even during a scan. Opened again while Windows still installs, the app says the same and waits;
an install Windows refused says Couldn't install, that nothing was installed, and Windows' reason. The version that opens says Finishing the update to it, in
the card and as the flyout's whole state, until it is ready or has failed. While Windows replaces
the app its stopped engine is that
replacement: the flyout says Restarting to update, Settings shows no problem, and the menu has no
Restart. A failure names its step (the free space, the download, the check of the signed release,
or Windows' switch), says nothing was installed where that is so, and offers Try again; a newer offer replaces
it. Undo is answered at once: Settings says Returning to the previous version, with progress, and
that RoleBand closes and opens again on it with the data as it was before the update; the flyout
says the same, and nothing is left to press twice. Only the session that pressed Undo knows it is on
its way: opened again with the previous version not back, the app says it couldn't return to it, that
the data is kept, and offers Try again. An Undo that cannot finish says
so in the same banner, that the data has not changed, with Try again and the reason below it; the
flyout says it too, never Returning to. When the previous version is no longer published, Undo is
not offered again: both say so, the flyout leads with Check for updates, and a newer release can
be installed over the failed one.
A failed update's card says that version couldn't finish, never Up to date, and keeps Check for
updates and Update: a newer release replaces it. The flyout says the update couldn't finish, with
Undo in the gold place and the newer release's banner when there is one, and the menu offers Undo
and Update to the newer release after Settings, never Restart. Every surface is drawn from one app
state, and a control appears only in a state where pressing it does something. The next open says Updated to, or
Back on with the undone version and that nothing was lost, read from the update's journal, until
a newer offer arrives; an undone version is not offered again. The flyout keeps only offers,
steps, failures and an undo under way.

**First open.** A small setup window of three steps, as Windows' own setup counts them, with Back
on the left and the way forward on the right. Welcome holds the engine: nothing runs before
Continue. Getting ready waits for the database and the service but not the model, and turns into
Setup stopped with Try again and the logs if one fails. The last step keeps the Mac's At login and
Ready together: the Start with Windows switch, how to keep the icon out of the overflow with a link
to taskbar settings, then Not now or Open Radar, both of which register the switch's choice first,
stay on the page if Windows refuses it, and complete setup only with an engine that answers. Set up
later and the close button keep the step; the icon, a double-click and Start reopen it there. There
is no placement step: the package installs where Windows puts it. The startup task is declared off.
Words that name the Mac, the menu bar or macOS have Windows forms (`launcher-windows-*`). An account
whose data folder already holds a database counts as set up, so an existing install never waits at
Welcome. The setup record is `launcher/setup.json` in the account's private state; the window
builds a page's rows once and updates them in place, so focus survives the engine's updates.

`Companion` holds the flyout's, the icon's and the menu's rules, `SettingsPanel` and `AboutPanel`
the Settings window's, `SetupFlow` setup's, and `FlyoutPlacement` and `TrayArt` where the flyout
opens and which icon frame shows. The windows only draw them, and the one-second clock never
rebuilds a link, so it keeps keyboard focus. The app's own
icon, in Start, the taskbar and Alt+Tab, is him in colour on a tile of night blue. Inside the
app's own windows, in the title bar (`TitleBar.ico`) and beside a heading (`AppMark.png`), he
stands on the window's grey with no tile and no glow, in both themes.
`brand/write_icons.py` writes them all, never edited by hand.

## Launcher installation guide

The disk image puts Start here before the app-to-Applications drag. The guide
opens in a browser before native setup can run, with Copy, Open, Allow first
open and Set up stages. Use a visible language menu, real macOS examples labeled
as examples, keyboard navigation and readable light/dark layouts. A no-warning
route skips approval instructions. Missing approval controls and different
warnings have contextual recovery, with manual Settings navigation alongside the
convenience link. Keep approval in Apple's UI.

Follow the native setup's action placement: Back stays on the left; forward and
primary actions align right, with secondary choices immediately before them.
Keyboard order follows visual order. Narrow screens stack actions at full width.

Progress is confirmed by the person following the guide. Never imply that an
HTML page detected a copy, granted approval or launched the app. Keep all assets
local and usable offline; show every stage when JavaScript is unavailable. The
guide never changes a security setting or removes quarantine.

## Where the code lives

The dashboard's layers and their import rules are in
[architecture.md](architecture.md#dashboard).

Five stylesheets load on every route, imported by `src/main.tsx`:
`design/tokens.css`, `design/overlays.css`, `design/surfaces.css`,
`design/dataviz.css` and `src/shell.css`. A keyframe or utility class that a
lazily loaded screen relies on must live in one of them or in that screen's own
chunk. Every other stylesheet is co-located with the component that imports it.

## Tokens and themes

### One vocabulary

`design/tokens.css` declares the whole vocabulary once, at `:root`, so every
route and portalled overlay inherits it. Stylesheets consume `--app-*` and
nothing else: no second namespace, no aliases, no token declared elsewhere.
A name may be *restated* on a scope, with no new name introduced, where a
surface scales as a whole: the posting's width steps set the ramp's own names
on `.jd-container` so its text, headings and facts step together
([Cover](#cover)). That is the only one.
`src/test/ratchet.test.ts` fails a set of extinct names (`--bg`, `--text`,
`--accent` and family), because a `var()` on an undefined name silently paints
as `unset`.

| Family | Tokens (`--app-` prefix omitted) |
|---|---|
| Grounds | `canvas`, `surface`, `surface-raised` / `-subtle` / `-sunken` / `-glass` / `-hover` / `-lift`, `selected` |
| Lines and text | `border`, `border-strong`; `text`, `text-muted`, `text-faint` (all AA) |
| Decor | `decor`: glyph strokes, dots, hairline chrome. Never text |
| Action | `action` (gold in dark, blue in light) and `action-ink` / `-soft` / `-line` / `-text` / `-ring` / `-glow` |
| Brand | `brand`, `brand-ink`: the logo's tile, the brand's gold in both themes. Nothing else wears it |
| States | `chosen-*`, `on-*` (see [Two states](#two-states)) |
| Status and data | `positive*`, `warning*`, `danger*`, `information`; `data-1` .. `data-4` for charts |
| Other | `bar`, `mark`, `ambient-*`, `shadow`, `shadow-pop`, `shadow-lift` (with `surface-lift`, a card brought forward under the pointer), plus the type, geometry and motion scales below |

Motion uses `--app-ease` for hover and pop, `--app-ease-travel` for things that
glide, and `--app-duration-fast` / `-medium` / `-slow` (120 / 180 / 260ms).

### Light and dark

`:root` is the light theme. Dark values live in `:root[data-theme="dark"]` and
again in `@media (prefers-color-scheme: dark)` for a root with no theme set.
The app sets `data-theme` on `<html>` from the viewer's choice, saved in
`localStorage` (a choice for this device; how the person arranges the
screens is kept with their settings,
[0027](decisions/0027-view-choices-in-local-database.md)). First-run setup is the exception: it
is always dark, without saving
that over the viewer's choice (`shownTheme` in `hooks/theme.ts`, and
`public/theme-boot.js` before first paint). Every colour token needs a value
in both blocks, and each block also sets `color-scheme`, the one signal the
browser has for drawing native UI (a select's popup, scrollbars) in the page's
theme rather than the OS's.

Never paint a literal colour in a declaration: it ignores the theme.
`design/literal-colours.test.ts` lets the per-sheet count of literals only fall
(palette definitions are not counted).

The nav rail has a palette of its own in each theme, dark in dark and white
in light, painted from its own `--rail-*` set in `shell.css`.

### Forced colours

Under `forced-colors: active` (Windows contrast themes) the browser repaints
text, borders and backgrounds from the person's own palette, so a figure drawn
only in background fills goes blank. Such a figure keeps its shape in a
`@media (forced-colors: active)` block that sets `forced-color-adjust: none`
and paints system colours only (`Canvas`, `CanvasText`), with a pattern or an
outline where the figure separated things by hue, as the pay card's split bar
and its swatches do (`job-detail.css`).

### Materials

A material is a body attribute a few screens share:
`design/materials/<name>-material.css`, selected by
`body[data-material="<name>"]`, set through `hooks/useBodyAttribute`. The one
material, register, is worn by Settings > Companies, Settings > AI
and Company profiles. A material carries layout only and restates no
`--app-*` token (`design/tokens.test.ts`); a screen that should look different
needs a primitive or token change. `tests/ux/material-parity.spec.ts` measures
the register screens against another screen in both themes.

### The contrast gate

`design/tokens.test.ts` checks each palette (light, dark, each material in
both) on three grounds: canvas, surface over canvas, raised surface.

- Every text token (`text`, `text-muted`, `text-faint`, `action-text`,
  `action-name`, `positive`, `warning`, `danger`, `information`) holds 4.5:1
  on every ground.
- `action-name`, the chosen name, is a step in lightness from `text-muted`,
  the idle name beside it, in both themes.
- `action-ink` holds 4.5:1 on `action`, and `danger-ink` on `danger`.
- `decor` holds 3:1 on every ground (the WCAG minimum for graphical objects)
  and stays quieter than `text-faint`.
- `decor` paints `color` or `fill` only on selectors listed in
  `DECOR_GLYPH_SELECTORS` (glyphs); an unused row also fails.
- The rail's own palette holds 4.5:1 on its grounds, and its chosen name is a
  step in lightness from an idle name in both themes: a name in a column of
  names that differs by hue alone reads as one of them.
- The light accent's chroma stays inside a band: enough that an action reads
  as one on a pale page, and no more, because the same colour paints every
  chosen tab, chip and nav item. The top bar's and the light rail's copies
  equal it.
- On the light top bar a status keeps its hue in the dot and says its words
  in the bar's ink (`--tb-warn-word`, `--tb-danger-word`); the dark bar's
  pale hues colour both.

If a colour fails, fix the colour, never the threshold. Quiet text uses
`text-faint`; `decor` is for dots, chevrons and strokes.
`tests/ux/a11y.spec.ts` runs axe on every route in both themes.

### Type

The ramp is whole pixels, declared once in `tokens.css`. Never write a literal
`font-size`; pick a role.

| Role | px | Carries |
|---|---|---|
| `display` | 30 | An instrument's hero numeral. Never a heading |
| `page` | 22 | Every screen's `h1` |
| `screen` | 18 | Card or zone heading (`h2`) |
| `stat` | 22 | Standalone numerals |
| `title` | 15 | `h3`, sector heading, tile title |
| `read` | 17 | Long-form reading: a posting's own text |
| `read-head` | 20 | A section heading inside a long read |
| `read-title` | 24 | A long read's own title: a posting's `h1` |
| `intro` | 34 | An onboarding screen's headline and its picture's figure ([Onboarding](#onboarding)). Never on a working screen |
| `name` | 15 | A row's primary string (a company name) |
| `body` | 14 | Descriptions, controls, tab bar, prose |
| `meta` | 13 | Secondary facts. The floor for anything that states a fact |
| `label` | 12 | Uppercase mono labels, column heads. The floor for chrome |
| `viz` | 11 | Instrument text with a text alternative only |
| `micro` | 12 | A secondary fact on a dense instrument row, in muted or fainter ink, never prose |
| `whisper` | 10 | A recognition label: uppercase, at the recipe `--app-type-whisper-weight` / `--app-type-whisper-track`. Never sentence case |

Rules that go with it:

- A row has one primary string at `name`; facts about it are `meta`, not
  `body`.
- `page` stays at least 1.2 times `screen` and no larger than 24px. A heading
  states its own `line-height` (about 1.15 to 1.3) instead of inheriting the
  body's 1.5 (`design/geometry.test.ts`).
- Only a selector named as a figure may give an `h1` the `display` size.
- When text will not fit, drop it or make room. Never shrink below a floor.
- A size change ships with the matching control heights, padding and weights.
- A register of hundreds of rows uses the upper steps (`name` over `meta`); a
  surface with a handful of choices uses the lower ones. Neither invents a size
  between steps.

Sans weight is four roles: `--app-weight-body` 400 (prose), `-ui` 500
(controls), `-name` 600 (names, titles, `h1`-`h3`), `-strong` 700 (emphasis and
uppercase micro-labels). The label of a button, tab, chip, segment or rail entry is `-ui`,
never `-name`, so a row's name outranks the controls around it
(`design/tokens.test.ts`). `design/sans-weights.test.ts` freezes the remaining
literal weights and lets the set only shrink. `design/font-weights.test.ts`
checks that every mono weight a rule asks for is a face the app loads.

### Geometry scales

| Scale | Steps | Carries |
|---|---|---|
| `space-1` .. `space-6` | 5, 10, 14, 20, 28, 40 | Every distance: gaps, padding, gutters |
| `control-sm` / `-md` / `-lg` with `-pad` | 28 / 10, 36 / 14, 44 / 18 | A control's height and its horizontal inset, as a pair |
| `radius-sm` / `-md` / `-lg` / `-xl` | 7, 9, 14, 18 | Chips, controls, cards, overlays |
| `icon-sm` / `-md` / `-lg` | 14, 16, 18 | An icon beside `meta`, `body`, `name` text |

- A control's height and inset come from the same step.
- `design/geometry.test.ts` rejects bare lengths from 4px to 48px (in px, or
  in rem or em read at 16px) in padding, margin, gap and radius, and off-scale
  control heights, in the sheets it enrols (the
  register screens, `ui/Card.css`, `ui/CompanyIcon.css`). Follow it everywhere:
  every other sheet's count of those literals may only fall
  (`design/rhythm-literals.test.ts`).
- A card's inset says how much room it has: `space-5` for a card spanning its
  column, `space-4` for a card in a multi-column grid or any card below 640px,
  `space-3` for a block nested in a card. No fourth value
  (`design/card-inset.test.ts`).
- One surface per zone. Zones inside a card separate by hairline, never by
  nesting another bordered card.
- A filter register draws no boxes. Its groups and its More filters door are
  bare rows. The door is set apart by position, a hairline above it, the
  Filters glyph it leads with and its chevron at the far edge. A frame belongs
  to a control inside (a Segmented, a field), never to a group of them
  (`design/filter-grammar.test.ts`).

### The page wash

`body` paints two ambient gradients from `--app-ambient-image`. Anything that
imitates the page ground (a sticky column header, a frozen toolbar band) paints
`var(--app-canvas)` plus `var(--app-ambient-image)` with
`background-attachment: fixed`, so it resolves to the same pixels as the page
and does not read as a plate. A raised or inset surface stays flat. A panel that
frames content is opaque, so the wash does not shine through it.
`tests/ux/settings-shell.spec.ts` checks the computed result. An imitator is never
inside an element that animates `transform`, `opacity` or `filter`: one first
painted there pins the wash to its own box, a band across the page that the
browser keeps after the motion ends. So a cover comes in under a veil of the
base colour that fades away (`patterns/cover.css`) rather than fading or rising
itself; `tests/ux/job-detail.spec.ts` paints the Workspace's month dividers
mid-entrance with the motion slowed and compares their pixels with the page's. The welcome's
planet stands on the plain ground: `html[data-ground="plain"]` drops the wash,
set by `public/theme-boot.js` before the first paint on "/" and the welcome and
cleared by `App.tsx` once anything else shows.

## The primitive tier

New UI builds on `src/ui/`. Do not hand-roll an overlay, a badge or pill, a
loading or skeleton state, a button or a clickable `div`. If no primitive fits,
extend the primitive (a new variant with its full state set) rather than
writing a screen-local version.

To see what a primitive already does before extending it, open the component
workbench: `npm run storybook` in `dashboard/`
([development.md](development.md#the-component-workbench)). Every component this
tier exports has a `*.stories.tsx` beside it, holding the states worth looking
at side by side; `src/test/stories.test.tsx` fails when one does not, so a new
primitive arrives with its entry in the catalogue rather than after it. A new
variant, modifier or state is added to the component's story in the same change,
and a story about something that opens arrives open; the same test fails when a
`ui-` class styled in `src/ui/` is drawn by no story. Those
entries are also what the accessibility sweep reads: every story is scanned with
axe in both themes ([testing.md](testing.md#suites)), so a primitive's contrast
and accessible names are held one component at a time rather than only where a
screen happens to show them.

| Job | Use |
|---|---|
| Any button | `Button` (see [Controls](#controls)) |
| A move to another screen in a button's or a text link's look | `RouterLink` (see [Controls](#controls)) |
| Floating surface | `Overlay` and its shells `Popover`, `Dialog` (with `DialogHead`, `DialogBody`, `DialogFoot` on the [window standard](#windows)), `Sheet` |
| Escape handling outside an overlay | `useEscapeLayer` (`ui/escapeLayer.ts`) |
| Status label or count | `Badge` (tone, variant, size); a job row's read-only label is `shape="tag"`. A badge is as wide as its content and its padding, the same on both sides, wherever it is placed, and its content is centred both ways; the workbench's Primitives/Badge shows the padding (Anatomy) and the layouts (Any layout) |
| A count on a navigation item (a tab, a rail entry) | `CountBadge`; its `className` places it and sets nothing else |
| Fetch states | `AsyncBoundary`, `ResourceLoadState` (shows only after 200 ms, so a short load never flashes), `Spinner`, `ProgressBar` (with no value, a running line for a wait nothing can measure) |
| Empty result | `EmptyState`; its page variant shows the light, and `light` picks what he does ([The light on a page](#the-light-on-a-page)) |
| On/off setting | `Switch` |
| Text the person copies to use elsewhere: a sentence for their assistant, a command | `CopyField` |
| A file the person keeps, drawn as a page that opens it; an empty page that takes one, chosen or dropped | `FilePage` (a state mark, a download corner on hover), `FileDrop` (named by the words on it, with what a press does as its description; keeps the keyboard while a file is on its way; a file let go beside it is refused, not opened in the window) |
| Pick one of a few modes | `Segmented` |
| Pick from a list | `Select` (native) or `FilterSelect` (searchable facet picker); one record from many, `PickList` with `pickListField` on its search, standing in the step or in a `PickLayer` under its field |
| Time of day | `TimeField`: typed, or picked from a list of half hours, each with an optional note |
| A dropdown of actions or choices | `Menu` with `MenuGroup`, `MenuItem`, `MenuCheck`, `MenuRadio`; it pads and sizes itself, so a caller never styles the popover around it. A menu of one row is that row: it fills the glass to its edge and takes its corner, with its focus ring inside |
| Toggle a filter | `FilterChip` |
| Filter register | `FacetGroup`, `FilterCheckRow`, `FilterGroup`, `FilterRegister`, `FilterDrawer` from `ui/FilterRail` |
| Search box | `SearchField` |
| Views of one screen | `TabBar` |
| Feedback and undo | `Toast` (`ToastProvider`, `useToast`) |
| Card anatomy | `Card`, `CardRow`, `CardMessage` |
| Glyph, company mark, key hint, help mark | `Icon`, `CompanyIcon`, `Kbd`, `InfoTip` |
| Short form of a name in a column, row or chip (*Est. TC*) | `Abbr` (full words on hover and for screen readers) |
| Words beside an element that cannot open a tip itself, as a mark under a card's title link | `Tip` (open while the caller draws it, near the window's foot above its anchor, cut at the window with a fading foot when it is taller; `roomy` for a list; hidden from screen readers, so the caller says it in its own words too) |
| A sentence with an element inside it (a link, a name in bold) | `Msg` ([copy.md](copy.md)) |
| Third-party text; engineering text behind the diagnostics toggle; chart | `Content`; `Diagnostic`; `EChart` |

A primitive that needs CSS ships it beside itself as `ui/<Name>.css` with a
`ui-` class prefix. A control used by two screens belongs in `src/ui/`.

Some shared pieces are classes rather than components. Use the class before
writing a box, label or table of a screen's own:

| Job | Class | Sheet |
|---|---|---|
| A card without `Card`'s heading, inset `space-5` (`space-4` below 640px) | `.panel` | `design/overlays.css` |
| A small uppercase label: a kicker, a group or column head, in faint ink; `.eyebrow-muted` beside it for muted ink, `.eyebrow-action` for a kicker that heads the way on (next steps, the pay a column leads with) in action ink. It stays selectable, so a drag copies it with the value it names; one over a control is marked chrome ([Text selection](#text-selection)). A role that needs another ink adds a rule that sets only the colour | `.eyebrow`, `.eyebrow-muted`, `.eyebrow-action` | `design/surfaces.css` |
| A table of rows with uppercase column heads and hairline rows; `.num` cells right-aligned in tabular figures | `.data-table` | `design/surfaces.css` |
| A compact table of figures by row, its row heads apart from its column heads. A screen that uses it imports the sheet itself | `.traj-table` | `patterns/figure-table.css` |
| A dialog's form: fields and labels in one grid, and its action row, with a destructive action set apart by `.is-leading`. It owns its labels: a field's `label`, and `.ledger-form-group-label` on the text that names a group of controls (a row of chips), which no `label` element can. A dialog's labels never take `.eyebrow`. A screen that uses it imports the sheet itself | `.ledger-form`, `.ledger-form-group-label`, `.ledger-form-actions` | `design/materials/register-material.css` |
| A list of facts as terms and values (`dl`). Only where a role's page is drawn, since its sheet loads with Job detail | `.kv` | `features/job-detail/job-detail.css` |
| A tile with one figure: label, figure and a line under it | `.kpi`, `.kpi-l`, `.kpi-n`, `.kpi-s` | `design/dataviz.css` |
| A one-line note where a list or panel has nothing to show, or its read failed | `.empty-hint` | `design/overlays.css` |
| The page numbers under a long list, drawn by `patterns/Pager` and styled nowhere else: their list, a page, the current page (marked as a chosen tab is, not a control) and a gap | `.pager-pages`, `.pager-page`, `.pager-current`, `.pager-gap` | `patterns/Pager.css` |

`.data-table` and the `.kpi` classes apply only under a root marked
`data-design-system="app"`; the others apply anywhere.

Every screen follows the same contract: co-located CSS consuming `--app-*`
only, type from the ramp, the route root marked `data-design-system="app"`
(shared surface classes in `design/surfaces.css`, `overlays.css` and
`dataviz.css` are scoped to it), and every `Dialog`, `Popover` or `Sheet`
passing `className="app-overlay"`. `design/settings-doorway.test.ts` finds
every overlay under `features/` and `shell/` and fails one without the class.

### The ratchet

`src/test/ratchet.test.ts` counts hand-rolled UI outside `src/ui/` against
`src/test/ratchet-baseline.json`. A count may go down, never up; a change that
lowers one lowers the baseline too.

| Marker | Counts | Use instead |
|---|---|---|
| `overlay-escape` | `key === "Escape"` handlers | `Overlay` or `useEscapeLayer` |
| `overlay-scrim` | a class containing `scrim` or `backdrop` | `Overlay`'s scrim |
| `loading-spinner`, `loading-skeleton` | `className="loading"`, `skel*` | `AsyncBoundary` |
| `badge-pill` | `chip`, `pill`, `tier`, `badge-*` classes | `Badge` |
| `hand-rolled-button` | a raw `<button` | `Button` |
| `click-target` | `onClick` on a `div`, `span`, `li` and similar | A real button or link |

The raw buttons that remain are known shapes (whole-row targets, palette
options, the dial's drag handle, the sync button, and the rail's theme toggle,
which wears the class of the rail entries beside it on the rail's own
palette). A new exception is paid for
by converting an existing one, never by raising the number.

Three more gates keep a screen from writing a shared recipe again. Each
freezes a list of names in a JSON file beside it, one per line, matched both
ways: a name that is not on the list fails and says what to use instead, and a
listed name that no longer exists fails until its line is deleted, so a move
onto the shared piece banks its win. They freeze names, not a count, because a
count lets a new copy in whenever an old one leaves in the same change. A name
on a list is inventory, not permission.

| Gate | Freezes | Use instead |
|---|---|---|
| `design/card-recipe.test.ts` | Selectors outside `ui/Card.css`, `design/overlays.css` and `design/settings.css` whose rules write the card: a 1px hairline, `--app-radius-lg` and a card inset, in shorthands or longhands, in one rule or over several in a sheet | `Card`, or `.panel` |
| `design/label-recipe.test.ts` | Rules outside `ui/`, `design/surfaces.css`, `patterns/figure-table.css`, `design/dataviz.css` and `design/materials/register-material.css` (the dialog form's labels) that set text in capitals (`text-transform: uppercase` or small caps), and inline styles in a component that do | `.eyebrow`; another ink is a rule that sets only the colour |
| `design/button-paint.test.ts` | Rules that set the paint or size of a button from outside `src/ui/` (colour, ground, border, corner, shadow, type size, weight, leading, tracking, height, padding), through a class a module hands the button or from a parent (`.x button`, `.x .ui-btn`); the modules that hand a button a painted class; a button's `className` the scan cannot read (a prop, an import, a name built at run time); and a tag that is neither primitive wearing `ui-btn` with a variant or size spelled out by hand. A button is `Button`, `RouterLink` and any tag the scan sees wearing that vocabulary. Placement and reveal (margin, width, flex, grid, position, opacity, visibility) stay free | A variant or modifier of `Button`; a class written as a literal, or a constant, table or function of the same module; `buttonClasses()` for a tag that can be neither primitive |

A second rule under a listed selector is a name of its own (`sheet :: selector
#2`), so a listed selector is not a place to add another copy.

Off-scale spacing is counted per sheet, as literal colours are:
`design/rhythm-literals.test.ts` holds each sheet's rhythm literals at its
number in `rhythm-literals-baseline.json`, which may only fall. The Features
page's sheet is in that file for its row drawings alone: a drawing is sized in
its own unit so it scales as one piece, and its lengths are proportions of that
unit, not distances on the page.

## Controls

Every clickable thing is `ui/Button`, `ui/RouterLink`, or one of the named
selection controls above. There is no other button class. `ui/Button` acts;
`ui/RouterLink` moves to another screen of the app: a router link that takes
Button's variants and sizes, so it keeps its address, middle-click and the link
role.

### Button

| Variant | Use for |
|---|---|
| `primary` | The one action this surface exists for. At most one visible |
| `ghost` | The default: openers, Cancel, diagnostics, row actions |
| `icon` | Icon-only square. Requires `aria-label` |
| `link` | A verb inside running text. Takes no size |
| `danger` | Destructive and not undoable |

Sizes come from the control scale: `sm` 28, `md` 36 (default), `lg` 44.
Modifier classes on top of a variant:

- `ui-btn-strong` on a ghost: full ink on a strong hairline, for the dense
  register screens.
- `ui-btn-square` on a ghost: icon only, square at its size, for a control
  that stands beside a ghost button of the same row as its twin (an app's
  gear beside its Connect). Requires `aria-label`.
- `ui-btn-quiet` on a link: an aside that must not outrank the content beside
  it ("Show 23 more").
- `ui-btn-tile` (with `ui-btn-tile-copy`, `-title`, `-description`): a
  full-width two-line opener. No nested controls inside it.
- `ui-btn-bar` on a ghost or icon: a button whose place already marks it as a
  control: on a floating bar's own glass (the bar over words selected in the
  notes), or at the end of a list's row (the question a past interview asks).
  No edge at rest, muted ink; on or open, the chosen paint.
- `ui-btn-inplace` on a ghost: a value changed in place among facts that are
  read, such as a role's Stage and Priority in its Pipeline block. It reads as
  the words around it, in the text's ink and the body weight, with no edge or
  ground, and takes the ghost's own frame only under the pointer, on keyboard
  focus and while what it opens is open. Its weight never changes with the
  state.
- `ui-btn-bare` on a bar-rank ghost: no fill at rest either, for a row of
  figures that are each a shortcut (the counts under This week's span), so the
  row reads as its figures, not as boxes.
- `ui-btn-tick` on an icon: a small ring the person ticks to finish something.
  The button keeps the icon rank's size for the pointer and draws the ring
  inside it.
  `data-tick="fill"` or `"empty"` plays the ring filling or emptying, after
  `--ui-tick-delay`; its sheet, `ui/ButtonTick.css`, loads with the screens
  that play it.
- `ui-beacon` belongs to `patterns/jobs/MarginBeacon` only: the compare and
  dismiss pills in a job list's margin.

`Button` defaults to `type="button"`; a form's submit passes `type="submit"`.

**Primary means scarce, not "commits state".** One primary per surface, and it
is what the surface is for (Apply on Job detail). A surface whose purpose
is done loses its primary: once the person has applied, Job detail's Apply
leaves and the posting has none. Many screens have
none: a list you scan has no single action. A verb repeated on every row is
never primary; it is a `link` or `ghost`. A dialog's primary is its purpose.
`tests/ux/job-detail.spec.ts` and `tests/ux/profile.spec.ts` count the visible
primaries in a browser.

**Never a button that navigates, never an anchor that acts.** A move within
the app that should look like a button or a text link is `ui/RouterLink`
(`variant="primary"`, `variant="link"`), never a `Link` wearing `ui-btn`
classes by hand. A compact link to a role is `patterns/jobs/JobLinkRow`. A
link that leaves RoleBand inside running text is `ui/ExternalLink` (new tab,
an `external` glyph after its words).

**Something to read beside unfinished work opens a new tab.** Every link out of
RoleBand does. A link inside the app does only when the person is in the middle
of something on the page they are on and the link is a page to read for it, so
their work stays open beside it: a round's "Read up on" its company, the company
name on a role in the pipeline (on both its tabs, so one link has one
behaviour), and the levels every company uses while Profile's levels are being
chosen. Those are `newTab` on `ui/RouterLink` and on
`patterns/companies/CompanyChip`, which draw the `external` glyph, so the
glyph means "opens a new tab" wherever it stands. Both take `APP_NEW_TAB`
(`ui/newTab.ts`), whose `rel="opener"` starts the new tab with a copy of this
one's session: on an engine that authenticates, a tab without it is locked
(`tests/ux/new-tab-signed-in.spec.ts`). A tab the person asks for themselves,
with Ctrl, Cmd or Shift held or with the middle button, needs nothing from the
link: `openNewTabsSignedIn` (`dashboard/src/api/localAuthentication.ts`) sees to
it for every link to a screen, so a component leaves those clicks alone. A link
that leaves RoleBand keeps `rel="noreferrer"`, so the page it opens has no hold
on this one. Every other move inside the app stays in its tab: opening a role,
going back, moving between screens, and a trip to Settings to change something,
whose result the page left behind in another tab would not show.

**A tag that can be neither primitive asks for the look**
([decision 0038](decisions/0038-a-tag-that-is-not-a-primitive-asks-for-the-button-look.md)).
A few controls cannot be either and must not be: Job detail's Apply leaves
for the employer's own page and saves the role as it goes, so it keeps the
anchor's address, new tab and middle click; the register's careers glyph is
the same shape at the icon rank; and the duplicate ledger's link to a role is
a `JobLinkRow`, which intercepts the click to open the posting over the queue.
Each takes its classes from `buttonClasses(variant, size, className)` in
`ui/Button`, never spelled out as `ui-btn ui-btn-primary ...`: the vocabulary
has one author, so a variant's whole state set reaches every tag that wears
it. `design/button-paint.test.ts` names a tag that spells it out instead. Only
`src/ui/` writes those names itself, which is how `ui/ExternalLink` carries
the `link` rank. The modifier classes above are recipes of their own and stay
free to name.

### Control rules

- A variant owns its whole state set: `:hover`, `:active`, `:disabled`,
  `:focus-visible`.
- No stylesheet outside `src/ui/` paints colour on a `ui-` primitive's states
  (`:hover`, `:active`, `:focus*`, `:disabled`, `[aria-*]`). A different look
  is a new variant (`design/primitive-states.test.ts`).
- Never redefine a shared class from a feature sheet.
- Hover must not imitate a semantic state. Move the fill on hover; leave the
  border to meaning.
- Clickable means focusable: no `<div onClick>`.
- **A clickable card is a container with one control inside**: a `<div>` card,
  one button on its title, and that button's `::after` stretched over the card
  (the numbered next steps at a posting's end, whose title is a link button or
  a link, and whose row wears the focus ring).
  Other controls in it stay siblings, so nothing nests. Test the whole-card
  click with `page.mouse`; Playwright refuses a locator click on a covered
  element.
- **A whole-row target** (a notification row, a review option, a point of the CV
  tab, the CV's pages, the posting's folding More like this heading) is a bare
  `<button>` or link carrying layout and no button chrome. It still owns hover,
  focus and disabled, and its ring is drawn inside, or around the CV's pages,
  which are paper.
- **A field that opens a picker** (a next step's day) is a bare `<button>`
  drawn as the field box around it, so a click anywhere on it opens the
  picker. It owns hover and focus, rings inside its edge as a field does, and
  takes the chosen edge while its picker is open.
- `src/test/control-inventory.test.ts` lists every class outside `src/ui/`
  that declares `cursor: pointer` and paints a box. A new name fails, and so
  does a listed name that styles nothing.

### Two states

Every on, selected or current look is one of two, each from one token set.

| State | Means | Paint |
|---|---|---|
| Chosen | One option among others, or the current item of a set (tab, chip, segment, option card, nav item, a row picked for Compare) | The action colour: `--app-chosen-wash` behind, `-line` around, name in `-text`, mark in `-mark` |
| On | A thing's own on/off state, set by a switch | Ink: `--app-on-fill`, `--app-on-wash`. Never the action colour |

- Paint keys on the element's own state: `aria-pressed`, `aria-selected`,
  `aria-checked`, `aria-current`, `:checked`, or a parent's
  `:has(> input:checked)`. Decoration inside an `aria-hidden` group uses
  `data-chosen`, and so does a button that opens a menu where it would
  toggle (a list row's saved star, which opens the stage menu): it carries
  no `aria-pressed`, says its state in its name, and keeps the chosen paint
  through `data-chosen` (`ui/Button.css`). Never a class such as `.on`, `.is-on`, `.active`,
  `.selected` or `.is-current`, in CSS or in a conditional `className`.
- Use `aria-pressed` for a mode, `aria-current` for the current one of a set
  of one-shot actions (an answer already given, asked again), and
  `aria-expanded` for a disclosure. Open is not chosen.
- A field holding a value it cannot take is marked `aria-invalid="true"`
  and wears the `--app-danger` edge from one rule in `shell.css`. A screen
  marks the field and paints nothing; the words that say why sit beside it.
- The name changes colour; the description under it stays muted. Never change
  weight to show state (it reflows the row).
- The chosen name (`--app-chosen-text`, from `--app-action-name`) differs
  from a muted idle name in lightness: the pale gold on dark, the ink on
  light, where a blue name of the idle grey's lightness would differ by hue
  alone. On light the wash, the edge and the marks carry the action colour.
- A glyph that is the whole control (a pressed icon button, a saved star) is
  a mark and wears `--app-chosen-mark`.
- A list option marks its choice with a tick and the chosen name, no wash. A
  flush row with no edge shows chosen as an inset bar in `--app-chosen-mark`.
- Two named exceptions change only the hue: a pressed `danger` button and the
  "not interested" list (danger hue).
- The nav rail paints chosen from its own set (`--rail-accent*`). On the dark
  rail that is its gold: wash, edge, name and a lit bar. On the white rail the
  chosen name is ink on a neutral wash with no edge and no glow, and the
  action blue paints only marks: the bar, the chosen icon, the Pipeline's star
  and a count.

`design/state-grammar.test.ts` and `tests/ux/state-grammar.spec.ts` enforce
this.

### Menus

- **The inset is the corners' difference.** `.ui-menu-body` pads the glass by
  `--app-space-2`, so with the glass's 1px edge every row stands 11px inside
  it: the glass's corner (`--app-radius-xl`, 18) less the row's
  (`--app-radius-sm`, 7). The row's corner then runs parallel to the glass's,
  and the first and the last row sit as far from the edge, top and bottom.
  Two groups part by the same 11px: room, a hairline, room (5 + 1 + 5). A menu
  of one row has no padding: the row is the glass's height and takes its
  inner corner.
- **A group draws a heading only when its rows cannot say what it is.**
  `MenuGroup label` draws a heading and names the group; `MenuGroup name`
  names it for a screen reader alone. Columns and Filters keep their
  headings; the stage menu draws none.
- **A key goes after the name**, through `MenuItem`'s `detail`, so every name
  starts on one edge and the tick keeps its place after the key. In a menu
  that ticks a row, every key keeps the tick's room, so the keys stand in one
  column. On a row with a `shortcut` the key is left out of the row's name,
  since `aria-keyshortcuts` already says it.
- **A key in a menu row is a plain faint character**: mono, `--app-type-label`,
  the body weight, `--app-text-faint`, with no box, edge or ground, always
  shown. The row is already the thing pressed, so the key is a reminder. A
  `Kbd` anywhere else keeps its box (the search field's slash, the command
  palette, the shortcuts sheet, quick capture, the notes).
- **The stage menu** (`features/applications/StageMenu.tsx`) has one shape
  wherever it opens (a Board card, a List row, the role page's star and its
  Stage row): the captures where offered (Add a next step, Add a comment), a
  rule, the five stages, a rule, the endings together (Withdrawn, Rejected,
  Role closed, and Accepted and Declined from an offer, each only where it can
  happen), a rule, then Remove from pipeline (at every stage) or Hide where
  offered. No heading and no date; the stages' and the endings' groups are
  named for a screen reader. The current stage is ticked. On a list row (Radar,
  Top picks, Passed over, Compare) a lit star opens the same menu under the
  star (`features/applications/RowStageMenu.tsx`, provided through
  `patterns/jobs/rowStageMenuSlot.ts`); the star names the stage and reads as a
  menu button, and an unlit star saves in one press
  ([0062](decisions/0062-a-role-leaves-the-pipeline-and-keeps-its-record.md)).

### Toasts and the way back

A destructive action takes effect at once and offers Undo in a toast:
`toast({ text, action, tone, duration, key })`. Status toasts time out,
but wait while the pointer or the focus is on them, so Undo never goes while
someone reaches for it; errors stay, and leaving the screen dismisses its toasts. Keep `danger` and any
confirmation step for actions that cannot be undone.

A toast sits in the window's lower right corner. On a screen whose content stops
short of the window it ends where that content ends: the posting's end on Apply's
edge, inside the side column, or 320 px wide where the column is narrower. The
screen says where through `ui/toastPlace.ts`, only while it is the one in front.

Hiding a role and bringing it back is one command on every list
(`patterns/jobs/useHideRole.ts`): a refused write is said and the role is drawn
as it was, and a hidden role always leaves something to press, a refused Undo
included. One role's writes go in the order they were pressed, and only the
newest draws and speaks. A screen brings its writes, its drawing and its words.

A stage move's Undo is one write, for the Board, the role page and a list row alike
(`features/applications/useStageMove.ts`): the engine takes back the move and all it did, and the card
is drawn at once as it was, with the days it had. An Undo that did not land says why and leaves
Undo to press again; one refused because the role has moved on does not
([0080](decisions/0080-an-undo-takes-back-a-whole-move.md)).

## Text selection

A control's label is not prose and does not belong in a reader's clipboard.
Selection follows what an element is, never its class name. One rule block in
`src/shell.css` makes these unselectable:

- Controls by role: `button`, `summary`, `select`, `label`, `[role="button"]`,
  `[role="tab"]`, `[role="option"]`, `[role="switch"]`.
- Declared decoration: `[aria-hidden="true"]`, `.sr-only`.
- Shared chrome classes: `.ui-btn`, `.stat-chip`, `.skip-link`, `.rail-item`,
  `.ui-badge`, `.chip`.

`a[href]` is deliberately absent: a link in running text stays copyable.

A label that names a value (`.eyebrow` over a fact, a column or row head, the
head of a list or report) stays selectable. In Chromium a drag that starts on
unselectable text selects nothing at all, not even the values after it, so an
unselectable label would break every drag that begins on it, and the top-left
head is where people start to copy a table. The copy then carries the label
with its value ("PUBLICLY TRADED Yes"), which is what makes a pasted figure
mean something. A label that names a control (a segmented choice, a row of
chips, a switch) carries `data-selection="chrome"` where it is written.

Inline pieces that sit side by side keep a space between them in the markup,
because a copy joins adjacent inline elements with nothing ("16:00" and "6 h"
paste as "16:006 h").

What a screen adds:

- `data-selection="chrome"` on a region that is entirely chrome (a toolbar, a
  legend), so a drag starting in its padding selects nothing. Never on a
  region that also holds content: in Chromium a drag anchored there selects
  nothing at all. A mixed region marks its chrome children.
- `data-selection="content"` on the element itself, for content inside a
  control (a job title inside a row link).
- `copyable` on a `Badge` that states a row's fact in a table (a source's
  status, a company's scan state), so a copied row keeps it.
- `dragSurface` from `src/ui` on a dragged element (the schedule dial). It
  cancels `mousedown` so a drag starting there selects nothing; a focusable
  drag surface focuses itself in its own handler.

A selection dragged out of a role's notes reaches the text's nearest edge, as in
a native text field: above the page its start, below it its end, beside a line
that line's near end (`notesDragEdge.ts`). The editor makes drag selections
itself and drops a pointer outside the page, so the notes answer for it.

Must stay selectable: job titles, descriptions, requirement prose, company
names, locations, requisition ids, apply URLs, every pay figure, dates, error
text, diagnostics, field values and explanatory note sentences. A heading over
a control (a filter group's name) is a label, not content.

Declare `user-select` only in `shell.css`, always with its `-webkit-` pair (the
build has no autoprefixer). `design/selection.test.ts` checks the source;
`tests/ux/selection.spec.ts` drags a real pointer across chrome and also proves
titles, descriptions, pay figures and field values stay copyable.

## Layout and breakpoints

### The app shell

The nav rail is `--app-nav-width` (72px), or `--app-nav-width-expanded`
(204px) when expanded. Below 860px it becomes a bottom dock that scrolls
horizontally. Each rail tab renders `patterns/PageHeader` with its rail label
as the `h1` (`patterns/page-header.test.ts`, `tests/ux/page-header.spec.ts`).
A tab shows its title unless its first row is its own views, which only the
Pipeline has: it leads with one row of its views and the tools of the view on
screen, and the top bar and the rail name the place. Its `PageHeader` is
`offScreen`, so the page keeps its one heading for assistive technology. The
Radar and Top picks draw their title over their toolbar row (search, the count,
Sort) and stay identical in this: the title, the toolbar, the filter column and
the list start on one line on both. Top picks' onboarding leads with its own
headline, so there its title is off screen too.

Every screen lays its title, its toolbar and its content in one frame, the
page measure (`--app-page-measure`, 1480px: the widest side column, a gutter
and a 1200 body), centred between the gutters, so changing tabs moves no edge at
any window width. `.main > *` gives it, and no screen sets a width of its own
on its page's children (`design/page-measure.test.ts`); a page under a tab
keeps its tab's frame. A block narrower than the frame, such as Top picks'
onboarding card, centres inside it, and a block that pins to the window (the
Duplicates console) meets the frame's edges once the measure caps the page.
The Pipeline alone runs the full width between the gutters: the Board's stage
columns are its content, and its four views share that width. The welcome
scene takes the whole window. `tests/ux/page-header.spec.ts` measures the
frame at 1440, 1920 and 2560: at 1440 the measure is wider than the room, so
any width passes there.

A page under a tab (Settings › AI › Activity, Top picks › Passed over) keeps
its tab chosen on the rail; the top bar adds the page's name after the tab's,
and the segment before it becomes the way back (`App.tsx`, `headerLeaf`).
The Pipeline's views (Considering, Board, Up next, This week) are both its tab row and
rail entries under its star. The star is the Pipeline's rail entry: it opens
Considering, and in the Pipeline it and the view on screen are both chosen,
the views on show under it. Anywhere else the views stay folded away until the
pointer rests on the star; then they drop in under it and push the rest of the
rail down, in a well open toward the star when the rail is collapsed and named
on a line when it is expanded. The dock lists the views in its row
(`shell/PipelineRailGroup.tsx`). Either way a view opens at a bare address and
finds its own filters again (`routing/useRememberedParams`).

The side bar has two groups: the work at the top and, at the foot, what is
about the person and the app. Every entry, the light and dark switch
included, is the person's to list and to place (`MENU` in `navigation.ts`,
[decision 0032](decisions/0032-the-side-bar-is-the-persons.md)). Each has a
switch, the view choice `sidebar.<id>`, and the order of both groups is
`sidebar.order` (`hooks/sideBar.ts`). A new install lists Radar, Top picks and
the Pipeline at the top and Profile, Settings and the light and dark switch at
the foot; Insights, Companies, Duplicates and Notifications start unlisted,
and the top bar's bell holds the notifications either way: its View all opens
the page, and on that page the bell is the chosen place
(`aria-current`). A place the side bar does not list still opens from the
Features page, the palette and every link to it.

Features (`features/menu/`) is the side bar's own place: always listed, last
in the top group under a short rule (`.rail-sep`), never switched off or
moved; with nothing else listed it stands alone, and a launch opens on it. Its
page has a panel per group of places (daily work, research, upkeep, the
person and the app) and a row per place: a drawing of the screen painted from
tokens with no text in it, the place's icon and name, what it gives, Open
(the light and dark row has Light and Dark instead), and the switch. A row
off the side bar greys its drawing and name. Restore the default menu puts
back the set and the order of a new install and offers Undo. Arrange menu
opens the side bar's arrange mode (`shell/useRailArrange.tsx`): every entry
but Features wears a dashed edge after one short shake, which reduced motion
skips; a drag lifts the entry, keeps its old place open and draws a line where
it lands, across the two groups too, and in the top group above Features; a
focused entry moves with the up and down arrows. In the mode a press takes
hold of an entry instead of opening it. The Pipeline moves with its views,
and a press on a view takes hold of the group as a press on its star does. A
move that was not saved is said in a toast on the page, and no move is made
before the saved order is read.
Done, or leaving the page, closes the mode. An entry a version adds declares
itself new (`isNew`): it wears a New tag on its row until the person opens or
switches it, and Features wears Top picks' dot until its page is opened.

The only marks on the side bar are
those dots; a count lit most days says nothing. On Top picks itself, a
pick that arrives while the list is open is offered as the list's update, as a
scan's end is on the Radar, and never moves a row under the reader; taking it
counts as opening Top picks and puts the dot out. If the update read fails,
Try again keeps the current list in place. The refreshed list waits for
Show the update. Top picks keeps the Radar's
Showing control in More filters, directly above Listed within, with two positions: its picks, and
the picks the person hid, each with the assistant's reasons,
what the person said and Put it back, its one way back: the row itself
carries no Restore there, as it does in the Radar's Hidden. Passed over lists only what the
assistant passed over, and the line where the picks end leads to it every
week, as plain text in a week with nothing passed over. The side bar opens
expanded or collapsed as the person last left it, a view choice too
(`sidebar.expanded`).

The top bar carries news only: new, and reposted on the days there are any.
Each is a lens on the Radar that a second press on the same chip takes off,
and the side bar's Radar entry takes either off as well. The Radar's total is
its toolbar's count, not the top bar's.

A list screen scrolls as one page: the title and tabs scroll away and the
toolbar docks at the top (`.app-toolbar`, `design/surfaces.css`). The
Pipeline has nothing above its row, so the row is at the page's top from the
start and stays there: the place draws it once
(`features/applications/ApplicationsScreen.tsx`), with the views as word tabs
at its start, and each view draws its own tools into it
(`PipelineRowContext`). The filters that are on take a line of their own
under the row's hairline, so a filter never moves the row: one chip each,
except a filter the view shows on its page, pressed while on (This week's
counts), which carries its own × there and takes no chip, so no filter shows
twice. Highlight instead and Reset all join that line when the row is short
of room; while every filter that is on shows on the page itself there is no
line, so they stay in the row, the search giving up width, and only a row too
narrow for them in every language opens the line for them alone. The Board and
Considering fill the window under the row with a frame that scrolls both
ways, its column heads at its top. Up next scrolls the page under the row,
and its month sticks under it. This week scrolls the page under the row too,
with no month heads.
Under the header, a list screen's count and its Reset all live in
`patterns/ResultsSummary`; Reset all clears every filter and lens, never the
search query.

A screen whose filters stand beside its list uses `patterns/RailShell` above
`RAIL_QUERY` and `patterns/FilterSurface` (a popover, or a sheet below
`SHEET_QUERY`) under it.

### Sticky bands

A dense list freezes what it is used with (search, filters, column heads) and
lets the page title and tab bar scroll away. Each sticky tier's `top` is the
sum of the bands above it, as a custom property or a measured value, never a
literal. A frozen band pays for its air in padding, not margin, and paints the
page ground ([The page wash](#the-page-wash)). No `overflow` on an ancestor of
a sticky element.

### Breakpoints

Prefer intrinsic layout (`column-width`, grid `minmax()`), then a container
query. Most layout questions are about a component's own width, and the
viewport is a poor proxy because the chrome around it changes width at the
shell's breakpoints. The job row uses `@container`, and `board-shell.test.ts`
keeps it that way.

Viewport widths are a closed set. `design/breakpoints.test.ts` scans every
`@media (max-width | min-width)` in CSS and every `(max-width: Npx)` string in
TypeScript and fails on a value that is not in its `FROZEN` map. A value whose
last consumer goes must leave the map in the same change. `@container` widths
are not gated.

| px | Owner |
|---|---|
| 1360 (min) / 1359 | The filter rail gets its own column (`RAIL_QUERY` in `ui/FilterRail.tsx`, and `rail-shell.css`) |
| 1240 | Profile walk's rail folds under the step; third top-bar stat hides |
| 1180 | Companies register bar column |
| 1120 | Page gutter step |
| 1100 | Intelligence field stack; the margin beacon docks to the viewport edge |
| 1080 | Schedule clock editor stack |
| 980 | Companies sector index; review decision bar |
| 900 | Company profiles shell |
| 860 | Rail becomes a bottom dock, toolbars unfreeze, filters become a sheet (`SHEET_QUERY` in `patterns/FilterSurface.tsx`) |
| 760 | Companies rows, review ledger, statistics head |
| 700 | Scope category toggle |
| 640 | Card inset contract (`ui/Card.css`), panels, Intelligence sheet |
| 540 | Phone chrome: top-bar labels hide; settings head, statistics, board sort |
| 520 | Companies row becomes a card stack |

A viewport threshold that TypeScript needs is a named exported constant read
through `hooks/useMediaQuery`, not an inline literal. CSS cannot use `var()` in
a media query, so a constant plus a test is the only way to name one.

Changing a breakpoint value moves where a layout reflows, and no test reads
layout. Check the screen in a browser at widths on both sides of any value you
touch, and at a phone width whenever you change a card.

## Focus and keyboard

### One focus ring

Wherever the keyboard lands, one ring says so:
`outline: var(--app-ring-width) solid var(--app-action)`, 2px, from the global
rule in `shell.css`. It clears 3:1 on every ground. A stylesheet may change only
where the ring is drawn:

| Variant | When |
|---|---|
| Outside, `--app-ring-offset` | The default: buttons, chips, switches, boxes and radios |
| Inside, `calc(-1 * var(--app-ring-offset))` | A field (text, search, select, textarea, an editable page), where the ring takes the place of the field's own border, so the two never read as two lines with a gap; or the control is flush with its container, or the container clips: tabs, list rows, index entries |
| None: the caret alone | A role's notes in its Workspace, the one exception. They are the page itself, with no box to ring, and a ring round a whole page of writing would frame it again. Named in `design/focus-ring.test.ts` and `tests/ux/focus-ring.spec.ts`; no other field may join it |
| On a carrier (`:focus-within`, `:has(:focus-visible)`) | The focused element is hidden or is only part of the visible control: `.ui-search`, the filter rail's search row |
| As an SVG stroke at `--app-ring-width` | A mark inside a chart or map |
| In `--rail-accent` | Anything inside the nav rail |

- Never a tint, halo, glow, bar or another hue for focus.
- Text fields ring on click as well as on Tab. A native select rings for the
  keyboard only (`ui/Select` marks pointer focus with `data-pointer`).
- A field stands inside its container's content edges, ring included. A field
  that reaches into a card's padding, or a ring that spills past it, looks like
  a misplaced box. A new kind of field (a rich text editor is a `div` with
  `contenteditable`, so by its tag it is not a field) joins the field rule in
  `shell.css` and the field lists of both checks below.
- A pop-up gives focus back to the control that opened it. `ui/Popover` gives
  it back without the ring when the pointer opened it (the opener wore none),
  so an Escape does not ring a button the person never reached by keyboard;
  the next key shows the ring. A cover or a dialog leaves the ring to the
  browser, so the row it came from is marked when the keyboard closes it.
- A dialog that opens on one of its controls focuses it in an effect of the
  component that renders the dialog. A callback ref, `autoFocus` or an effect
  inside the dialog runs before `ui/Overlay` notes the opener, so closing would
  leave focus on nothing.
- A save can take away the control its dialog was opened from (a round's
  Prepare, once it has notes). The block that drew the control then hands focus
  to the nearest one for the same thing (the round's edit), and only when the
  person has not moved it elsewhere.
- `outline: none` only beside a named carrier, or on an element that only
  script focuses.
- A question whose answers must not lean either way (the usage-sharing
  question, `patterns/privacy/ConsentPane`) opens with focus on the question
  itself, never on an answer: a browser rings a button that script focuses
  before any click, and a ringed answer reads as chosen. Enter there does
  nothing. The first Tab lands on the answer already given when the question
  is asked again and marks one, since pressing it changes nothing; otherwise
  on the answer that shares nothing.
- An entry a jump lands on (the application feed's month menu) takes focus and
  wears a landing ring for 2.4 s: the same width, hue and place as the focus
  ring, drawn on its own layer (`::after`), so a pointer jump is marked too and
  the focus ring underneath never fades with it. It fades out; under reduced
  motion it holds still until the feed's timer takes it away.
- A link that sends the person to another screen to do one thing lands on
  it: the link names its place in the address (`/settings/plugins#stock-prices`,
  `routing/landing.ts`), and the screen scrolls that section to its top and
  focuses the control the link promised, or the section's heading when it
  offers two equal ways in. A card above that finishes loading later does not
  push the place down: the screen keeps it at the top for two seconds, and
  stops at the person's first scroll, click or key. A screen opened without a
  place stays at its top with nothing focused.
- In a combobox, focus stays in the field and the active option
  (`aria-activedescendant` or `aria-selected`) wears the ring inside, over the
  hover fill. The command palette's field draws no ring of its own: focus
  never leaves it, the palette always has an active option, and two rings
  would leave the eye to choose. For the same reason a list that holds focus
  itself, with no field over it (`FilterSelect` without a search, `TimeField`),
  draws none: its active option does, and is kept in sight as it moves.

`design/focus-ring.test.ts` checks every focus rule and suppression;
`tests/ux/focus-ring.spec.ts` tabs through screens in both themes.

### Overlays and Escape

`ui/Overlay` owns portal, `role` and `aria-modal`, focus capture, Tab trap,
focus restore, scrim click and scroll lock. Escape goes to the topmost layer
only: each surface registers with `ui/escapeLayer`, and one window listener
hands the press to the top one. Never add your own Escape listener.

Layers stack in three ranks (`ui/Overlay.css`): cover 60, toast host 110,
dialogs, sheets, popovers and the palette 120. A layer above a cover that
carries a control sets `data-above-cover` to join the cover's Tab ring.

### Windows

A window (`ui/Dialog`) asks one thing over the screen. The standard below is
where every window is headed; a window moves onto it when it is next reworked,
and quick capture (`features/applications/QuickCapture.tsx`) is the first.
Until then the others keep their own `width` and markup.

- **Three widths**, named by `size`: `small` 440 asks a question, `medium` 600
  holds a form or a list to choose from, `large` 720 holds a reader or a
  table. Never a width of its own.
- **One anatomy**: `DialogHead` (the title, and the thing the window is
  about), `DialogBody` (the only part that scrolls), `DialogFoot` (the
  actions, pinned, a destructive one apart at the start as `.is-leading`). On
  a short window the actions stay in reach. A form may stand between the frame
  and its parts.
- **What was typed stays.** A window or a composer holding changes closes
  only by Cancel or Escape, never by a press outside (`closeOnScrim` false
  while it differs from how it opened); while its save is on its way nothing
  closes it, so a failure is said beside what was typed. Another capture
  chosen from the palette leaves such a window as it is, and replaces only
  an untouched one. A field that is part of a page has no such hold, so its
  words wait for it instead ([Fields on a role](#fields-on-a-role)).
- **One question per window.** A second question is a second step in the same
  frame. A window on the standard opens at a fixed distance from the top of
  the screen, not in its middle, so a step that changes its height keeps its
  width and its top edge.
- **On whole pixels.** The browser works out a window's place, half the free
  space beside it and either half the free space or a share of the screen
  above it, and that is rarely a whole number of pixels. A window between
  pixels has its lines and letters spread over two on a screen that does not
  draw a pixel as a whole number of its dots. The page itself is laid out on
  whole pixels, so only the window suffers. So `Dialog` shifts its window onto
  them (`ui/wholePixels.ts`), and again when the window or the screen changes
  size.
- **Choosing one record from many** uses the palette's kind of list,
  `ui/PickList`: unframed rows, one highlighted row worn with the ring inside,
  the arrows move it and Enter or a click chooses. The field above it is the
  combobox (`pickListField`), which keeps the keyboard; the rows are not tab
  stops, and Enter in the field with no row does nothing. Never a stack of
  buttons inside a form, and never a cap on the matches it is given: every
  one can be reached by scrolling. A search that asks a server for its
  matches asks for more than the list shows (Profile > Location asks the
  place search for 30), so a place further down is scrolled to, not lost. Names that begin with what was typed come first, then names that
  hold it (`pickMatches`).
  - **Two forms.** In the step, the list stands under its field at a fixed
    height where the window gives it room (quick capture, the offer's
    company). In a layer, `PickLayer` opens it under its field, as wide as
    the field, over what is below, so the page or the window keeps its size
    and place while the person types; it shows six whole rows, then scrolls
    with its scrollbar in sight (Profile > Location, the Top picks places).
    The first Escape, or a press outside, closes the layer and leaves the
    window open; the arrows bring it back.
  - **Rows that cannot be chosen** stay in the list, dimmed, with the reason
    on the right ("Added"); the arrows pass over them and Enter or a click
    never chooses one. A **group heading** names the rows under it and is not
    a row. A **pinned row** stays under the scrolling list, in sight when
    nothing matches, and is the arrows' last stop ("Another company").
  - Nothing matching is one plain line in place of the rows.
  - A row is named by what it shows, its detail and reason included, and
    carries no `aria-label` of its own: a name that differs from the visible
    text fails axe's label-content-name-mismatch and leaves a voice user
    saying words that are not on screen.

### Fields on a role

What a person types on a role outlives the field it was typed in. A comment, a
next step, either one's edit, the offer's notes and a card's composer keep
their words by role and field (`features/applications/unsavedWords.ts`), and a
new field of this kind uses it too.

- **Leaving keeps the words.** Another tab, another role, Back, or a second
  composer opened over the first: the words are there on return, and an edit
  they were typed in is open again without taking the keyboard. They last
  until the app's page closes. An edit with nothing typed in it is closed.
- **Cancel drops them, and Escape in an edit or a composer does the same**,
  because the person chose to. Escape in a line that adds (a comment, a step)
  leaves the role as Back does, so those words stay.
- **A save clears only what it sent.** Words typed while it was on its way
  stay for the next save, and one save of a field runs at a time, also when
  the person left and came back meanwhile.
- **A save that fails keeps the words**, and says so: the offer's notes and a
  card's composer beside the words while they are in sight, and every other
  field, or one that has gone, in a toast.
- **A save that lands late moves no one.** Its edit closes, and the keyboard
  stays in the field the person has gone on to.

### Keys

- `TabBar` is an ARIA tablist with a roving tabindex: Left, Right, Home and End
  move the selection.
- `⌘K` / `Ctrl-K` opens the command palette anywhere, except over words
  selected in a role's notes, where it links them; `/` focuses search; `?`
  opens the shortcuts sheet (`shell/KeyboardShortcuts.tsx`).
- The palette's Capture group (Add a next step, Add a comment, Save a role)
  leads its list. A command whose name, or a word of it, begins with what was
  typed comes before the role search, so Enter runs it; text that names no
  command searches first. Words are found by the interface language's own
  rules, since Chinese writes no space between them.
- The capture commands open quick capture
  (`features/applications/QuickCapture.tsx`) over the screen, which stays
  where it was: a window on the standard ([Windows](#windows)) in two steps.
  The first chooses the role from every role in the pipeline, the one touched
  last on top; the second takes the words, and Cmd or Ctrl and Enter saves.
  Over a role's posting it opens on the second step, for that role. Save a
  role ends on the first step: a role found on the Radar is saved as it is
  chosen. Each write goes through the role's save command, so a board, a
  posting or an application page behind the window reads the role again.
- In a role's notes, selected words show a bar of styles over them; `Alt F10`
  moves the keyboard into it, the arrows walk it and Escape leaves it.
- On a job list, `j` / `k` (or the arrow keys) move between rows, Enter opens
  the role, `s` saves and `c` adds to Compare.
- Duplicate review answers `d`, `t` and `n` with a verdict.
- While the side bar is being arranged (from the Features page), the up and
  down arrows move the focused entry, across its two groups too.
- On an application's page, `m` opens the stage menu at the bar's star and `i`
  adds an interview; while a stage menu is open, here or on a Board card, `1`
  to `5` move to the stage it numbers. One stage menu is open at a time: `m`
  moves one opened from the Stage row to the star.
- A Board card's and a List row's menu lead with Add a next step and Add a
  comment; while it is open, `n` and `c` choose them. Each opens a composer
  attached to the role (`features/applications/CardComposer.tsx`): the field,
  a due day for a step, and the primary. Cmd or Ctrl and Enter saves and the
  role reads again in place; Escape closes and drops the words. A posting's own
  stage menu does not offer them: its Workspace holds the same fields.
- A single-letter key ignores presses with a modifier and presses inside a
  text field. Review's verdict keys also step aside while a modal is open,
  because a stray press there would record a decision.
- A new key is added to the shortcuts sheet in the same change.
- A skip link to `#main-content` is the first stop on every page.

### Motion

Animate `transform`, `opacity` and `box-shadow`, never layout. `shell.css`
collapses durations under `prefers-reduced-motion: reduce`; a sheet with its
own animation adds its own reduced-motion block. The welcome screen's motion
primitives (`features/scope/motion/primitives.tsx`) honour it via
`MotionStage`.

A thing that changes place on a screen (a card that changes column, a row that
leaves a list) is measured by hand and played with `animate` from `motion/mini`,
through `ui/motionPlay.ts`: read where each element is drawn,
let React commit, read where it rests, and play the difference back to nothing.
The difference is divided by the element's zoom (its drawn width over its
`offsetWidth`): a measured box is in the window's pixels and a translate in the
element's own, and parts of the app draw under CSS `zoom` (first-run setup, the
interview form). A layout-animation library that measures without that
correction starts a zoomed element in the wrong place. `motionOff()` is the one
check for reduced motion and for a browser with no `Element.animate`; under it
every move is a cut to the same end. A row that leaves plays out as a copy over
its list, hidden from assistive technology and inert, while the rows under it
close up by transform: nothing animates a height or a margin.

- The Board (`boardTravel.ts`): a dropped card glides from where it was let go
  into its place, and the cards around both places move aside; one let go over
  its own column glides home. A move from the card's menu travels once the menu
  is shut, one through the interview form once the move is saved, and a refused
  move travels back. A carried card goes on from the hand to any place the
  board's frame shows at least in part, the frame cutting what lies past its
  edge, and fades in only at a place none of which shows; a move from the menu
  travels only between places wholly in view, and fades in elsewhere. The moved card's mark is its own edge in the action
  colour, never a ring at an offset (which reads as a second edge beside its
  border); it holds through the travel and 400 ms more, then fades, and under
  reduced motion holds as long and goes at once.
- The Radar and Top picks lists (`patterns/jobs/useListGlide.ts`): a changed
  filter, sort or page keeps the rows drawn while it reads, and they quieten
  only once the read outlasts `--app-duration-fast`, so a quick answer swaps
  with no dimming. While they wait the rows are inert (`ListStale`): no
  pointer, no key, no focus; an open related section stays drawn with them.
  When the answer comes, a row that stays slides from where it is drawn, even
  part-way through the last glide, a row that leaves fades out as a copy where
  it stood, in a stand-in for its list as wide as it was and with its row
  metrics, so its cells keep their shape even when the answer has no rows, and
  a row that arrives rises 6 px into place, the first six a beat apart. Places are read against the list's host,
  so a scroll between the two reads moves nothing, and only rows on screen
  before or after move. The first read, with nothing
  to keep, draws loading rows under the list's own head, sort buttons and all,
  so the rows that replace them start where they did.
- Next steps, in the Workspace and in Up next (`rowMotion.ts`): a ticked step's
  ring fills and its words quieten, then its copy fades fast, and the rows
  under it set off as it is all but gone: the copy and the row rising into its
  place are never both readable, and nothing stops between the two. The done
  count rises into its place. A step opened again leaves the
  done list the same way. A second tick never waits for the first one's motion.
  In the Workspace, everything around the steps in the page's column closes up
  with them: in the side column that reaches the Pipeline block and the CV and letter block. When
  that column is held in the window at its foot, what is above the steps comes
  down instead: the block that holds them travels as one, its hairline with
  it, and each copy stays where its row was.
- Folded lists in the Workspace (`rowMotion.ts`): the done steps, the
  interview rounds that are over and a run of changes in the Activity feed open as a ticked step's fold played backwards:
  what stands around them in the page's column moves to its new place at once,
  as far as a tick's does, their rows fade in as it ends, and the arrow turns. Folded again, the list plays out as a
  copy that fades where it was drawn while the rest closes up. A second press
  while a fold plays lands in its end at once, with nothing left moving.

## Icons

There are two icon sets, split by job, and the product's own mark.

- **UI glyphs:** `ui/Icon` with an `IconName`, backed by `lucide-react`. Names
  are RoleBand's own; to add a glyph, add a row to the `ICONS` map in
  `ui/Icon.tsx`.
- **Company marks:** `ui/CompanyIcon`, backed by Simple Icons: catalog marks
  bundled, the rest in lazy shards. `ui/brandIcons*.gen.ts` and
  `ui/brandIconShards/` are generated by `npm run gen:brand-icons`; never edit
  them. Use `hasBrandIcon` to decide whether a mark exists.
- **Assistant app marks:** `ui/AssistantMark`, for the apps a person connects.
  Both are one-colour marks drawn by `BrandGlyph`, so a pair matches in size and
  greys at rest and takes its colour under the pointer like a company mark.
  Claude's is its company mark; the Codex app's is drawn for the set
  (`ui/marks/codex.ts`: the app's cloud with its prompt cut out), because the
  icon set has no OpenAI mark. A letter never stands in for either.
- **The product mark:** `ui/BrandMark`, the light with his lantern
  ([0070](decisions/0070-a-small-light-with-a-lantern-is-the-icon.md)), at the
  head of the rail and in the mobile header. He is in his own colours and stands
  on the page with no tile, still, and only a light page lays a shadow under him.
  The picture is the first frame of his small sheet (`brand/small_light.py`), one
  square to a CSS pixel, so do not resize him to fit a place. He can leave the
  rail for the top bar ([The light in the top bar](#the-light-in-the-top-bar)).
  `brand/write_icons.py` draws every PNG in `public/`, never edited
  by hand; the Mac app shows the same light ([Native launcher](#native-launcher-updates)).
  A browser's tab shows him in his colours with two sparks, as tall as the square and
  with no lantern and no tile (`tab-*.png`). One picture serves every tab strip, dark, light or in a
  theme's colour, so `index.html` offers no light and dark pair. The touch
  icon and the installed app's icons show him in colour on night blue.
  The README shows him with no tile, `brand/icons/light.svg`, because GitHub's page
  is white, black or grey by the reader's theme and his glow lets each through. The
  Mac install guide shows the app icon's tile, `brand/icons/logo.svg`, the icon a
  person is about to drag. A square fills whole pixels on a sharp screen when the
  tile is 45, 67.5 or 90 px a side, and the other picture 52 by 47 or 104 by 94.

Never inline an `<svg>` glyph, a Unicode character or a CSS `content:` glyph
as an icon. Chart and map SVG is data, not an icon. A company's brand colour
is an emphasis state, not its resting look, and any official hex goes through
`brandInk()` before it is painted (some are near-black and disappear on a dark
card). `src/companies.json` is the only per-company literal in the dashboard.

## Screen shells

### Tab screens

A rail tab is a place with standing content: a list, a queue with a backlog,
or settings. It renders `PageHeader`, then its toolbar, then its content.
`TabBar` has two looks. Pills are a row of their own under a page title.
Words (`look="words"`) are for a bar that shares its row with other things,
the Pipeline's views beside their tools and a role's Posting, Workspace
and CV under its title: a view is its word, and the chosen one has a short mark at
the bar's foot, on the row's hairline. A word bar is a large control tall;
`band="row"` makes it the height of the toolbar row it stands in.
Settings (`routes/SettingsRoute.tsx`) and Profile mount
`ui/SettingsDesignSystemRoot` and build their sections from `ui/Card`; the
shared component styles are `design/settings.css`. Every section
heading is a real `h2` or `h3`.

### The light on a page

`ui/Light` plays the light with his lantern ([0070](decisions/0070-a-small-light-with-a-lantern-is-the-icon.md))
from the sheet `brand/` draws for every app. A scene (`ui/lightScenes.ts`) says which clips follow
each other. A page has one, over its title, and he moves only for something that happened:

| Where | What he does |
|---|---|
| An empty page a person meets once in a while: the Pipeline, Compare, Notifications, Activity, Companies, Insights' Pipeline | `GREETS`: lifts the lantern once as the page opens |
| Filters or a search hid everything | `LOOKS_ABOUT`: looks to both sides once |
| Any other empty page, a daily one above all | `STANDS`: only blinks |
| The way out of any of these is pointed at or focused | Holds the lantern up until it is not |
| The first scan is about to start | Wakes, then stands |
| The first scan runs | Walks a few steps and opens the lantern's light when more companies were read, at most every eight seconds; between walks he stands with it lit |
| The first scan is on hold | Lies down and sleeps |
| The first scan is stopped | Stands still with the lantern out and an exclamation mark |
| Top picks' onboarding and first setup's assistant screen, on the picture's field of dots | See [Onboarding](#onboarding) |

He is never beside an error or a rejection, nor in a table, a form, a dialog window or a small
panel (`inline` and `preview` have no light). A `Cover` fills the window, so its empty page is a
page like any other. He is hidden from screen readers, so the words say the
state. Under reduced motion each scene is one picture, and a hidden tab stops him. A place sets
his size with `--light-square`, whole pixels to a square of the drawing: 2 on an empty page, 3
during the first scan. He stands on the page with nothing around him but his glow, and a light
page lays a shadow under him.

### The light in the top bar

On a page without a scene of his, the light plays in the top bar (`shell/topBarLight/`). He jumps
from his corner in the rail over the window's top edge and lands in the bar's free stretch, so on
his way he crosses no word. There he stands, and now and then does one thing: walks, hops, greets,
swings the lantern, looks about, sneezes, trips, or visits an end of his room. The quiet after each
is 9 to 24 seconds, no thing comes twice running, and after 5 to 9 of them he goes home for 4 to 8
minutes (`WAITS` in `performer.ts`).

- He is on a layer of his own under every overlay. It moves nothing in the bar and takes no press
  but on his body: a click makes him hop. He keeps between the title and the controls
  (`.route-spacer`) with his glow and all, steps aside at once when that stretch shrinks, in the air too, and stays
  in his corner when it leaves him under 48px to move in, or when something covers the bar.
- What the scan says comes before play, ranked as in the Mac's menu bar: he stands still with the
  lantern out and an exclamation mark when it needs the person, walks and looks about while it
  runs, and sleeps while scans wait.
- A right click on him, in the bar or in his corner, offers the two of Play, Stand still and Back to
  the icon that are not in force. Settings > Preferences offers all three to a keyboard. It is a view choice (`top-bar.light`), and
  he plays until the person says otherwise.
  A choice is answered at once, wherever it is made; his rest at home ends for it, and for a scan.
- Under reduced motion he is the still icon in his corner, with no menu. A hidden tab and his open menu hold him.

### First-run setup

A fresh install runs the welcome intro, then asks how to set up
(`/welcome/setup`): with the person's assistant, or by hand through Profile's
own walk in setup mode (`routing/setupMode.ts`). There is no other copy of the
steps, so a change to Profile's steps changes setup with it.
While it runs, setup has the window to itself: the rail and the top bar are not
drawn (`App.tsx`, while setup mode is not off), and the palette and global keys
do not open. The walk draws its own header, an eyebrow with the step ("Setup,
step 2 of 7") over "Set up your radar", with a line in the action colour under the steps for how
far along it is, and stands as one centred column, at most 1320px, a little
below the top (`walk.css`, `.walk--setup`). Setup's way out is a quiet link in
that header, and its one primary is the last step's Start. Setup asks for the
level alone: roles that state no level keep their default, and Profile offers
that choice. Before anything has been read (`holdsNoRoles`), the walk shows no
counts: the funnel names the answers, and the level rungs and the Summary show
none. A launch at "/" draws nothing until the install says whether it is set up
(`App.tsx`), so a fresh install meets the welcome without the board flashing
first; while the welcome is read, the shell fetches Profile's screen
(`preloadProfile`) and the welcome primes the walk's catalog
(`primeScopeCatalog`), so setup opens on its first question.

Setup mode is on only for an install with no profile and no saved scope; the URL
flag never turns it on alone. The walk starts blank and runs straight through:
the three answers that decide, the two that sharpen, then the Summary, with no
Save on its rail. The two that sharpen are marked Optional, in setup and in
Profile alike; while one still keeps everything, a quieter Skip sits beside
Continue, which keeps its place on every step. The Summary holds the pay floor:
setting it writes nothing, and Start writes it after the scope, so a failed scope
save leaves no floor. The last step names the companies the install follows (a
fresh install follows the whole curated list, `company_store.ensure_builtins`)
and asks which to scan, through the same bulk follows and confirmations as
Settings > Followed companies; its Start is the one commit. Companies the
person named to their assistant are not asked for again: the step names them,
and Start follows each the set did not already follow, after the set's
question, asking first, one at a time, about each whose site needs the
person's agreement; a no to one leaves it unfollowed and Start goes on. A
named company the set covers is followed with the set, under the set's one
agreement, and asked about no further. Setup goes on once every follow has
saved: a failed one is said on the step, which stays, and Start again follows
what is still unfollowed. With names to follow, Start waits for the register. That step belongs to
the Companies feature and `routes/ProfileRoute.tsx` composes it, so neither
feature imports the other. Each step is a history entry: Back steps through
setup and from its first step to the two ways in, then to the welcome, never out
of the app, and a reload opens the step it left. The answers, the held floor and the companies choice stay
in the tab (`features/scope/setupStash.ts`, sessionStorage) until a save takes
them; nothing reaches the server before Start. Set up later leaves without saving
and keeps them; until a save configures the install, the empty board and Profile
offer Finish setting up, which opens the two ways in, so a chat left part way
carries on there too, and the next launch offers setup again.

**The two ways in** (`features/scope/firstSetup/FirstSetup.tsx`) are two doors
of one size, side by side in the middle of the window, the assistant's first.
Back, to the welcome's sharing question, and Set up later stand in the window's
top corners, where the walk keeps its own. Each door is a quiet card with a
small drawing of its path, a title, a line and one fact: the time it takes, or
how far setup has come. The whole door is the control: one unseen button lies
over it, named by the title and described by the line and the fact, and the
door wears the focus ring while that button has the focus. Choosing the
assistant turns on assistant access, with writes, when it is off, and opens the
assistant screen. When no assistant is found on the computer
(`assistants_found` in `GET /api/setup/state`), the door stays open and says
what it needs in place of the time, since the search can miss one. Once an
assistant has saved answers, both doors say so, and By hand carries them into
the walk through the setup stash (`firstSetup/handOff.ts`), the companies named
among them, and opens on the first step they leave open. An answer the person
gave in the walk, every world or no pay floor included, wins over the
assistant's when By hand is chosen again. A discipline saved as
one family of a Discipline card (Engineering Management of Engineers) shows that
card partly chosen, its hint naming the family, and a click takes the card whole.

**The assistant screen** (`/welcome/assistant`) is the
[Onboarding](#onboarding) pattern with two steps: one sentence to say, then the
first scan. Its picture is every company within reach (the welcome's figure
over the field of dots), an arrow, and the radar card: the walk's radar pyramid
in its funnel drawing (the layers alone) beside the five step names, the same
width and height as the field. It reads `GET /api/setup/state` and assistant
access again while the window is visible,
and `firstSetup/setupView.ts` decides what it shows:

- **First.** Nothing saved and no assistant at setup: the sentence that
  connects the assistant and starts setup, or the short one for an assistant
  already connected, with Terminal as the quiet fallback.
- **Starting.** An assistant called first setup in the last ten minutes and
  nothing is saved: the mark at the line's start, the sentence gone.
- **Getting to know you.** Each saved answer moves the mark one seventh of the
  way, short of step 2. Each of the five the funnel draws fills its level and
  brightens its name, and every answer dims a share of the field. The pay floor
  and the companies only move the mark and thin the field: their values are in
  the chat's table, where the person approves them.
- **Ready.** All seven saved: the card's edge brightens once, what is left of
  the field turns gold, and the status says to answer yes in the chat.
- **Waiting in the chat.** No call for ten minutes with answers saved:
  everything stops and the connected sentence returns for that assistant.

A saved level's value shows over it under the pointer or the focus, and a press
keeps it until the focus leaves; a level not saved has none. The mark never
moves back while an answer is saved; with every answer taken back it starts
over from the first step. The arrow marches only while an assistant works; reduced motion
holds it still. Once the Board has its filters, by either way, the screen opens
the Board.

The first pass ends when every followed company has been read once (`ever_read`
of `required` in `/api/status`). Until then an empty board shows the light
([what he does](#the-light-on-a-page)) and the scan's state (about to start;
running, with the companies scanned and when to look again; on hold and why; or
stopped, with Scan now), and the list is read again as companies are read. A list during the pass says how far it has got.
After it, an empty board tells its own filters apart from what the person is
looking for, and the last page of a list says where to change either; while the
person follows only some companies, following more comes before changing the
Profile.

The welcome intro is a scene: a planet on a canvas (`welcome/Globe.tsx`) turns
under a gold scan line while the cities RoleBand reads light as it passes, and
the reader can drag it. The line first shows already whole, top to bottom
along the planet's western edge (`scanEntry`), never growing in from the top.
Its geometry and drag are pure modules (`globeView.ts`, `globeDrag.ts`); its
cities are generated (`introCities.gen.ts`). It is decoration (`aria-hidden`), holds one frame under
reduced motion, and takes its colours from the tokens. The usage-sharing
question is asked in the same scene: the planet dims and keeps turning, and the
question takes the place of the intro's words (`ConsentPane`, `look="scene"`).
Only its look differs from the one-time dialog: the words, and so the record,
are the same, and its two answers stay one look and one size.

### First-run setup magnification

On a window larger than the design, first-run setup is the 1440 x 900 design
drawn larger by one factor: every block keeps its size and its place against
every other, every text keeps its line breaks. It is never a new layout for a
large window. `features/scope/setupZoom.ts` sets the factor in `--setup-zoom` on
the root element, and `setupZoom.css` applies it as CSS `zoom` on the root only
while `.app.in-setup` is drawn, so the board and every other screen keep their
plain size. Why this and not larger tokens or a scale transform:
[decision 0001](decisions/0001-setup-magnification.md). A posting is not
magnified: it steps by width ([Cover](#cover)).

- **The factor** takes six tenths of the room the window has beyond the
  design: the room is the lesser of its width over 1440 and its height over 760
  (the fixed steps with Back and Continue in view), and the factor is
  1 + 0.6 x (room - 1), at most 1.3 and never below 1. A 1728 x 1000 window is
  drawn at 1.12, a 2000 x 1100 one at 1.23, and the cap is reached at
  2160 x 1140. Taking all the room would cost the long steps (Discipline, World,
  Companies) rows above the fold. It follows the window and is not rounded to
  steps, so turning the browser's own zoom up never makes setup smaller.
- **Only where text scales.** An engine that rounds each letter to whole pixels
  (Chrome on Linux, with font hinting) would rewrap a line and move one card's
  title out of line with its neighbours. Before it magnifies, setup measures the
  sans face at 12 and 13 px, at the factor and at the cap, on new elements; if a
  width strays from proportional by more than half a percent, the factor stays
  1. The check waits for the sans face to load.
- **Type and lines.** A heading at 1.3 is the ramp's own size, magnified: the
  ramp in [Type](#type) is unchanged and setup adds no size to it. Borders and
  focus rings snap to whole device pixels, as under the browser's own zoom, so a
  1 px line stays one device pixel thick.
- **Window units.** Under the zoom, `vw` and `vh` are measured from the real
  window and then magnified. Every window unit a setup screen can draw is
  divided by `var(--page-zoom, 1)` in its own rule; `--page-zoom` is set only
  inside `@supports (zoom: 1)`, so a browser without `zoom` divides by 1 and
  draws setup at its plain size. It is a value set at run time, like
  `--rail-shell-top`, not a token, and the one such name a primitive's sheet
  may read. A window unit on a screen setup never draws
  is listed in `setupZoom.test.ts` with the reason.
- **Media queries and scripts** read the real window, not the magnified page.
  No setup rule may depend on a viewport breakpoint above 1440 px
  ([Breakpoints](#breakpoints)). A box placed from `getBoundingClientRect` and the
  window's size lands off by the factor: the planet converts its pointer and
  its backing store (`onCanvas` and `backingDensity` in `globeView.ts`),
  `ui/Popover.tsx` divides every measure by the zoom and places itself again
  when the zoom changes (the Location step's place search opens in one), and
  `patterns/companies/CompanyChip.tsx` and `patterns/FilterSurface.tsx`, which
  do not, are unreachable from any setup screen.
- **Drawn by the browser.** The open menu of a native select, `title` tooltips
  and scrollbars follow the browser and may stay at their plain size.

The proportion test walks every setup screen in windows drawn at 1.06, 1.12,
1.18, 1.23 and 1.3, and plain in the window each factor divides them to, and compares every visible element's box and every
text's line count, in page pixels, within 2 px. It runs in WebKit and in Chromium
without font hinting, the engines that magnify; the suite's own Chromium checks
that setup stays at 1.

Two dialogs are magnified the same way: the interview form
(`features/applications/InterviewDialog.tsx`, the offer form shares its box),
drawn at a fixed 1.15 so its month and times are easier to read and hit, and
quick capture (`features/applications/QuickCapture.tsx`), so the words the
person types read as large as in the interview form. Each box sets
`--page-zoom` and `zoom` inside `@supports (zoom: 1)`, so the Dialog's window
units divide by its factor and it still fits the window; at 540 px and
narrower it is drawn plain. Neither holds a pop-up placed from a position:
quick capture draws the month a day is picked from in place. Text rewrapping under an engine
that hints letters is accepted there: a form is not compared against a design.

### Onboarding

What a feature shows before it is set up (`patterns/onboarding`). It is a
pattern of its own, used only for that moment: once the feature is set up, the
screen is its working self. One centred column, at most 920px: a headline at
`intro` (an `h2` under the screen's off-screen `h1`), one line under it at
`read`, one picture of the result, the steps on one line with the current one
marked, the step's action, and one quiet footnote. It may leave the working
screens' type rules; the tokens, the weights, the focus ring and both themes
stay the app's.

- An action the person takes elsewhere, a sentence to say to their assistant
  or a command for Terminal, is a `ui/CopyField`: the whole text in mono, one
  button named by it. A press copies exactly that text and says Copied for two
  seconds. When the browser refuses the clipboard, the text is selected and a
  line says to copy it by hand; it never says Copied. It rings inside its edge,
  as a field does. The mark of the app the text is pasted into leads the text
  inside the field, behind a hairline: the assistants' marks on a sentence for
  an assistant (only the ones it is said in, when that is known), Terminal's
  glyph on a command. A mark never sits on a label above the field.
- The screen asks nothing of its own. It mirrors what was saved elsewhere, read
  again while it is on screen, and never promises when something will arrive.
- When setup happens in the person's assistant, the action and the picture's
  parts come from `patterns/assistantInvite`: the sentence with its Terminal
  fallback, the access switch's line, the field of dots and the arrow. Top
  picks' onboarding and first setup's assistant screen both use them.

Top picks' onboarding (`features/opportunities/TopPicksOnboarding.tsx`) has two
steps. Step 1 is one sentence that connects the person's assistant and starts
the setup conversation in it; Terminal is the quiet fallback, the engine's
command for the chosen assistant and then the sentence's second half. An
assistant already connected is given only the second half. While anything
refuses the setup's saves, Settings › AI's own switch for it comes first:
Allow assistant apps to connect, or else its "Tuning the radar" change, in
every state below. Every detail of setup is in the chat, so the screen only
shows that it moves and says the chat is where it happens: the headline, line
and picture stay, and the steps become the pattern's progress line, as wide as
the picture, with the assistant's mark on it and one status line under it
(`features/opportunities/setupProgress.ts` decides which):

- **Starting.** An assistant called a Top picks operation in the last ten
  minutes (`setup.last_call_at`) and nothing is saved; an older call shows the
  first screen: the mark at the line's start, the sentence gone.
- **Getting to know you.** Something is saved and an assistant called in the
  last ten minutes. The saved answers move the mark through the line's first
  three quarters, one equal share per stage the engine names before the trial.
- **Reading.** A run is open (`reading` in `GET /api/picks/state`): the figure
  over the dots counts the roles read of those it was handed, the dots are
  read in order and the card is lit; the mark moves on toward step 2.
- **Waiting in the chat.** No call for ten minutes while setup is unfinished:
  everything stops, the mark rests grey, and the connected sentence returns for
  that assistant. With nothing saved, a quiet chat is the first screen again.

The mark never moves back, and stops short of step 2: the stage after the
trial turns the checks on, and the list takes over at that moment. The mark
pulses, the arrow marches, the dot being read breathes and the mark glides to
each new place; reduced motion and the quiet state hold all of it still.

The light stands on both pictures' fields (`patterns/assistantInvite/FieldLight.tsx`, his small
drawing), and the dots around his lantern shine. What he does is what the engine says:

- All of him stays on the field: at a dot by its edge he stands as near as he can, and his light
  reaches it.
- Before setup he greets once, and goes where the person points in the field.
- While the assistant asks, he stands with the lantern lit, and is glad when an answer is saved.
  In first setup he goes on first, to a company the answer leaves in reach and nearer the radar
  (`lightDot`). No letter flies there, since no role is found yet.
- While Top picks' assistant reads, his lantern is at the dot being read: each new count, he
  walks on to it. For each new pick (`reading.picks`) he is glad and a sealed letter flies from
  the lantern to the card. The dots of the picks stay lit: one found while the screen is open is
  where the reading was, and earlier ones are spread over what was read.
- While setup waits in the chat he lies down, the lantern out.

He takes no press and covers neither the figure nor its caption. Under reduced motion he is one
picture in his place, and no letter flies.

### Dense register

Settings > Companies is the pattern for a large set that must be read and
scanned. One column, fixed tracks, rows on a minimum height. Three sticky tiers
(toolbar, column head, section heads) with derived offsets. Sections are
sticky headings, never boxes, and nothing is hidden behind a disclosure. A
side index of sections navigates without filtering. A narrow width drops
columns in order of redundancy, but never the status dot; a label it hides is
clipped visually rather than set to `display: none`, so screen readers keep it.

### Cover

`patterns/Cover` is the shell for studying one thing, or a few, over the list
it opens from. Job detail and Compare use it.

- Opened from a list with `navigate(to, { state: { backgroundLocation } })`,
  the list stays mounted underneath with its scroll and filters, and the cover
  is a modal `ui/Overlay` with no scrim. Back and Escape pop history.
  `coverBackground()` in `routing/paths.ts` computes the background. Covers do
  not stack, except a role opened from Compare.
- A role opened from a Pipeline view (`pipelineViewUnder()` in
  `routing/paths.ts`) opens beside the rail, not over it: the role is a page
  of the Pipeline, not a reading over a list. The rail stays live and keeps the
  star and the view under the role marked; pressing that view goes back, as
  Back does, and asking for it in a new tab leaves the role open. The cover is not modal then: the rest of the page behind it is
  inert (`BEHIND_COVER` without `BESIDE_COVER`), the rail keeps its place in
  the tab order, and Escape goes back. Back lands on the view's link to the
  role shown last, which takes focus and wears `data-returned` for
  `RETURNED_MS` (`patterns/Cover.tsx`, 1.2 s): the card or row it sits in
  holds a mark in the action colour, then fades it. The mark is drawn inside
  the thing's own edge, over a card's border or a row's dividers, never as a
  ring at an offset beside them; a List row's cells each carry a slice of it,
  the pinned tools cell too. A return by the keyboard lights the link's
  focus ring instead, which already says where the person is, and draws no
  mark.
  A posting opened from the Radar keeps the whole window.
- Reached by URL, the same body is the page's one `main` landmark. A role
  opened from a role that is the page takes its place as the page, one
  history entry on (`steppedFrom` in its state): nothing is stacked on it,
  and Back, by the bar, Escape or the browser, returns to the first.
- The bar: Back, a frame line (`role="status"`), a spacer, secondary verbs, at
  most one primary. It wraps instead of using a breakpoint.

**Job detail** (`features/job-detail/`) is the screen for reading a posting;
its primary is Apply, an anchor wearing the primary classes; Compare and the
save star come first, as icons. Tailor CV is not in the bar: it is a step on
the way, offered at the end of the read and by the Workspace's step.

- **The pay panel leads the main column**, and the employer's text follows it
  directly. The role requirements panel is off the screen
  (`SHOW_REQUIREMENTS`) while its worth there is decided.
- **The text is set for reading**: `--app-type-read`, the text colour, across
  its column, left-aligned with no automatic hyphenation (`patterns/jobs/PostingText.tsx`). `sectionBlocks.ts` draws each line as what the server says it is
  (`lines`: a heading, a list item, an item of a list inside one, a paragraph).
  Where the server gives none, `descriptionShape.ts` reads the shape back from the
  plain text for display only: bullet marks and runs of three or more
  unfinished one-line paragraphs are lists, a paragraph of three or more lines
  is a list, a short line ending in a colon is
  a sub-heading, so is a title of a few words with no closing mark that
  stands before whole sentences or a list, and anything unclear stays a
  paragraph. The stored words are
  never changed. A posting with no text of its own says so in one quiet line
  (`.jd-empty`), not in the reading size.
- **A long read has its own type ramp**: the text at `--app-type-read`, its
  section headings at `--app-type-read-head`, the posting's title at
  `--app-type-read-title`, each a clear step above the last. Sections are
  parted by room alone, with no rule over a heading.
- **The header's places** are the server's `places`: each office once, as its
  canonical label, then any country the posting names with no office in it.
  The source's own strings stand only when that list is empty.
- **A section's heading is sticky** at the top of the reading column until the
  next section's pushes it out. Stuck, its words stand level with the first
  line of the side column (`--jd-head-inset`), so the two columns open on one
  line. In its place it draws no ground. Stuck
  (`data-stuck`, set by an IntersectionObserver in `stuckHeadings.ts`, since
  CSS has no stuck state outside Chromium), its ground is the canvas, solid,
  with a hairline at its foot as the bar has: nothing passing beneath shows
  through or is blurred, and a line passing under it goes under an edge.
- **The bar carries the role** once the posting's heading has left the scroll
  box: title, company and level in the bar's middle, at the heading's left
  edge. It is a copy for the eye (`aria-hidden`).
- **The pay panel leads with the employer's figure and writes each figure
  once.** A stated yearly base that is split leads as the total built on it,
  "Estimated total compensation", with the base on its own line directly
  under the headline, in the ink of the employer's figures. Any other figure
  the posting states is the headline itself: a yearly base under "Stated base
  salary", an hourly or monthly base rate as its full-time year under "Base
  salary from the posted rate" with the rate as posted beneath it, a total
  under "Posted total compensation" or, when the posting calls it so,
  on-target earnings, and anything else as posted. An estimate with no
  employer figure in it is the headline only when no figure was found in the
  posting, and no line says the posting has none: "estimated" on the
  headline and on every part already says the figure is ours, and the claim
  would be false whenever the reader missed a figure. Where the posting or its employer is why
  there is no split (a period or basis it leaves open, a mix each person
  picks), one sentence says so, with no tag that says it again in two words.
  Nothing is said that the headline already says (a rate, a stated total),
  nor about what RoleBand does not compute: a level it cannot place, pay
  outside the US, a plugin with no split, a posting not yet read for pay.
- **A posting with no pay figure and no estimate** draws no panel, read for
  pay or not; the person reads the posting itself below. The one exception is
  a plugin answering pay that has not read the company: the panel is that one
  line, with no heading, no word in the figure's place and no bar. Nothing
  docks.
- **One posting gives place to another in a cover that stays open**
  (`postingTurn.ts`): by a link on the posting (a similar role, a twin), whether the
  cover is a dialog over a list or the page itself. Both route error
  boundaries are keyed once for every posting, so the cover and its bar are
  never opened again. The posting on show stays, inert, until the
  next has loaded: the screen is not emptied to a loading line between two
  postings; a wait past 200 ms, the app's moment for any loading state, draws
  a line running along the bar's foot (`.jd-waiting`), still under reduced
  motion. Then the reading area (`.cover-scroll`) turns in one view
  transition, named for the length of the turn only: the old posting leaves
  first, the new one rises in, at its top, after its own late parts have landed. A posting reached by
  going back or forward in history opens where this cover left it. The bar
  stays in place.
  Reduced motion, a browser without view transitions and a window that draws
  no frames get the same change with no motion; so does, from its second
  posting on, a browser that held the page still before its first turn began
  (one that draws the pictures in software).
- **The pay panel's small copy** (`JobCompDock`) grows at the top of the side
  column while the last 170 px of the panel leave, and goes back with the
  scroll; under reduced motion it is absent, then whole. It grows by a grid
  row, so the column below moves by layout: the one place a layout property
  follows the scroll, because the column has to make room.
  `readingChrome.ts` writes both to the elements on the scroll event.
- **The side column is sticky** under the bar at the page's top inset and has
  no scroll of its own. Rows of a column taller than the window come into
  view at the end of the page. Its More like this section folds to its
  heading, a choice this browser keeps for every posting (`similarFold.ts`).
  It also folds by itself with the scroll: it stays open while the column
  travels to its stop line, so rows below the window's edge rise into view,
  and folds once the column is held, over the same scroll as the pay copy
  grows, so the column is never taller than the taller of its heights at the
  top and while reading. A
  pay panel that starts leaving before the column is held waits for it; with
  no pay it folds over 170 px from the stop line. Back at the top it opens
  again. It lists at most two roles per category. Opened while reading, it stays open
  for that posting, and none of this changes the kept choice; under reduced
  motion it shuts in one step halfway along. It never folds where the folded
  page would no longer scroll past the fold's end, since that would move the
  scroll. A posting whose pay copy docks keeps the page long enough for the
  scroll to reach the panel's full exit, so a short text never ends with the
  hand-over half done. Its rows are quieter than a list's rows: names in the control
  weight, the likeness muted.
  In one column, at 860 px and narrower, the column follows the description,
  nothing docks and the bar keeps to its controls.
- **A posting opened from a list stands alone.** `openJob` carries only the
  list it covers in history state, so the bar has no way to step to the rows
  around it and `j` / `k` do nothing on it; the way to another role is Back
  to the list, or a link on the posting.
- **A posting ends on its next steps** (`.jd-end`), under the employer's
  text, however it was opened: 1 the role's CV, then 2 Apply on the company's
  site, which opens the posting there. Each is a clickable card. The first
  follows the CV: *Tailor your CV for this role* opens the hand-off to the
  person's assistant, *Review your CV* opens a draft it put on the role, and
  *Your CV is ready*, ticked, opens the one they chose and leaves Apply as the
  lit step. While the role could not be read, a press on that card reads it
  first, and offers a new CV only once it is known that none waits. Apply saves the role first; opening the hand-off writes nothing, and
  taking its sentence starts the CV. *Saves the role to your pipeline* shows
  while it is unsaved; a role already saved takes no second write. A role
  already applied ends on nothing, and the bar's Apply leaves with the steps.
- **The hand-off** (`TailorCv.tsx`, over `patterns/assistantInvite/HandOff.tsx`)
  offers a button for each connected assistant that opens it with one sentence
  typed in, over that sentence to copy for any other. Either way starts the CV:
  a role in Considering or outside the pipeline moves to Researching, said
  beforehand in the hand-off's last line and after in a message whose Undo puts
  it back where it was. Where the person's settings let no assistant make the
  change, it says the assistant gives them the file, never that a draft comes
  back; *Ask for changes* says the same.
- **A role's Interviews block shows what is to come** (`WorkspaceInterviews.tsx`).
  Changes to the rounds proposed from mail or the calendar wait over them. A
  round behind the person with no outcome asks *How did it go?* (`OutcomeAsk`)
  above the rest until it is answered. The next round to come in the sequence
  leads: its name, then its day, time and format at full text strength with the
  call link at that line's end, its tools (edit, calendar file) at the row's end
  on hover and focus, and its preparation: the checklist and its notes, or the
  way to start them. Each later round is one line, its name and its day; only
  the next round shows preparation. A round is named, never numbered. Under Add
  interview, the rounds with an outcome fold under one line that counts them
  (*3 past*), the same control as the done steps' (`FoldedRows`), closed at
  first and absent while nothing is past. Opened, they are a history, newest
  first: each row is its outcome's mark in the ticks' column (a circled check,
  cross or dash, whose title and accessible name say the outcome; no outcome
  word is written), a hairline joining the marks, then the round's day and time
  (`recordMoment`), its name and its notes under the name. The moments share one
  column as wide as the widest and never wrap; the name and notes wrap.
- **The Pipeline block reads; two of its values are changed in place.** Its
  rows are a label and plain words. The Stage value and the Priority value
  are `ui-btn-inplace` buttons: at rest they read as the other values, in the
  text's ink and weight, starting on the values' edge, with no frame, icon or
  caret; under the pointer, on keyboard focus and while their menu is open
  they take the ghost's frame. Stage opens the stage menu under it, the one
  the bar's star opens, so a move from the row is the star's move (Interviewing
  asks for its date first), an ended role's row included; Priority opens the
  priority menu. A long stage name wraps inside the column, its frame growing
  with the lines.
- **A role's CV and cover letter sit under Pipeline in the Workspace's side
  column** (`DocumentsSection`), each drawn as a page (`FilePage`), the CV's
  first, side by side, with only its name under it: the page's mark says
  whether it waits or went, in words on hover. While the role
  is in Researching, Networking, Applied, Interviewing, Offer or Accepted, an
  empty page (`FileDrop`) takes a file the person made, chosen or dropped on
  it. Kept, the page is marked Ready to send. When the person's move applies
  to the role, or they press Mark as sent, the drafts go with the
  application: the pages then show the copies that went, marked Sent, and New
  version brings the empty pages back for the next one. Once anything was
  sent, one row under the pages says when, in the Pipeline rows' form: Sent
  when the pages are the copies that went, Last sent when they are drafts that
  followed. Its clock opens Document history, the same popover as Application
  history (`RecordTimeline`): each send with the files that went together, and
  each draft waiting, newest first. Both histories put the newest record first,
  in runs of one day under the day's name, small and muted: Today, Yesterday,
  then its date (the year only when it is not this one). Each record below is
  one row, its time then its words (an all-day interview says All day in place
  of a time), with no dot or rail: the times of every day share one column that
  never wraps, so a record's age never narrows another's words, and words wider
  than the row end in an ellipsis. A file's name in the history opens it. Pressed, a
  page opens its file in a dialog (a PDF in the browser's own viewer, text as
  text) with Download; a draft adds Replace and a bin that asks first, and
  once the role is applied to Mark as sent, named for the drafts it records
  (Mark CV sent, Mark letter sent, Mark both sent), which turns into Undo in its place
  while the dialog is open; a copy that went is read only, and its Posting button
  turns the reader to the posting as it read on the day that send was recorded,
  and back. It keeps the long read's sizes at every width: its title, then every
  section's heading, then the text, with a sub-heading at the text's size in the
  name weight; no heading sticks. An application that kept no copy says so in the
  middle of the reader, and one whose posting had no text yet shows its title and
  says that. In a window too narrow for both, the reader's controls take a line
  under its state. While a file of its kind is on its way, Mark as sent, Replace and
  the bin wait for it, and a reader closed after following a replacement gives the
  keyboard to the page in its place. Pointed at, the page's corner offers Download.
- **A CV the person's assistant made waits for them** as a page named *CV draft*,
  with no mark, in the empty page's place or beside the CV they chose, at any
  stage. Its reader offers *Use this CV*, which turns into Undo in its place, and
  *Ask for changes*, which opens the hand-off with a sentence about this draft
  under the head, the draft still in view. Where another CV was chosen before,
  *Use this CV* asks first, naming that file, since it is deleted, and offers no
  Undo; when the engine holds a CV other than the one asked about, it asks again
  about that one.
  Mark as sent comes with the choice, and Replace once its Undo is gone; once sent
  the one Undo takes back the send. A draft that is gone or replaced while it is open closes its
  reader, which never turns to a draft the person has not read. The Workspace's CV step reads in
  the person's language from its kind: *Tailor your CV* opens the hand-off at the
  step, and *Review your CV* opens the draft. Ticking *Review your CV* chooses the draft on
  the page, and one that replaced it since is refused. The refusal, here and in Up next, says
  that the CV changed and to review it, never to try again: a second tick would choose the new
  draft unread. Where the role has a chosen CV already,
  the tick finishes the step and chooses nothing: the draft takes that CV's place only in the
  reader, which asks first. The open role is read again
  every 15 seconds while it is on screen, and the Workspace's Activity with it, so
  an assistant's draft shows without
  opening the role again.
- **The CV tab** (`CvTab.tsx`) follows Workspace once the person's assistant put a
  CV or notes on the role, and shows what those notes say of the CV against the
  posting ([0076](decisions/0076-an-assistant-leaves-notes-on-a-cv.md)). The app
  judges nothing and offers no field to write in: the work goes on in the
  person's chat, and *Back to chat* is the way there. The open questions lead;
  then each thing the posting asks under Strong, Thin or Missing, with the CV's
  own lines and where they stand. A group's name holds under the tabs. The marks
  differ in form (full, half, dashed), never in colour alone. The CV stands in
  the side column in place of the Pipeline section: its score, then its pages,
  drawn from the file (`cvPdf.ts`, loaded with the first CV) with the quoted
  lines marked; a point pressed marks its own lines more. A Word file, or a PDF
  that cannot be read, is a `FilePage`.
- **A CV's score is one ring** with the number in it, *Fit for this role*, and what
  the usual CV scored, in words that never change with the result. It belongs to
  one file: a newer draft has none until it is scored, and a CV that went shows
  none.
- **The Workspace's side column is drawn in one go** (`usePostingPipeline`):
  the blocks that lead it, then the Pipeline section and the documents under
  them. While the role, the saved arrangement or the Workspace's own code is on
  its way, the column waits for all of it: a section drawn first would be pushed
  down as the blocks arrive, from under a press aimed at it.
- **A posting that opened with no text reads it** from the employer's site
  once the page is shown (`postingText.ts`), when the detail says it can
  (`description_readable`); the open never waits on the site. Under the
  Description heading, from 200 ms, a running line (`ProgressBar` with no
  value) and *Getting the description from Spotify…*; from 6 s the line keeps
  running, the site is said to be slow and the posting on it is offered in a
  new tab; a read that found nothing stops the line and offers Try again
  beside the posting. One live region says each change and stays when the
  text comes: it then says the text came, never the text itself. The text
  comes in where the line stood, and the posting is read again behind it,
  since its text also moves what the pay panel says. A new open of a posting
  whose read failed asks again, which the server answers from its memory of
  the failure for ten minutes without asking the site; Try again asks the
  site at once. A posting nothing can read says *No description for this
  role.*

Job detail steps up on a wider window, by the width of its own scroll box
(a container query, `posting`, so no window breakpoint is added) and never by
its height. Each step widens the frame and its gaps and sets the posting's type
one size up, together, so the pay panel, the side column and the text keep
their weight against each other, and the main column stays about 40 ems of the
reading size, so a line keeps a comfortable length while it fills the column.
Why steps and not CSS `zoom`:
[decision 0014](decisions/0014-posting-width-steps.md).

| Box width | Frame | Gaps | Text / heading / title |
|---|---|---|---|
| up to 1499 | 1200 | 40 sides, 44 between | 17 / 20 / 24 |
| 1500 | 1360 | 56, 56 | 18 / 21 / 26 |
| 1900 | 1520 | 64, 64, main column 1.5 to 1 | 20 / 23 / 28 |
| 2400 | 1680 | 72, 72 | 22 / 25 / 30 |

The steps restate the type tokens on `.jd-container` only. The bar sits outside
the scroll box and keeps its size, as do the menus, pop-ups and dialogs the
posting opens, which are portalled out of it: they are the app's chrome, not
the read. At 860 px and narrower the posting is one column.

A columnar cover (Compare) uses the window's width itself. **Compare** (`features/compare/`) runs full width with up to three
roles (`COMPARE_CAP` in `context/JobWorkspace.tsx`): sticky column heads with
the role and its verbs (save, hide, remove), a field ledger from
`attributes.tsx`, and one description column per role. It is not a rail entry;
it opens from the margin beacon, Job detail, the top-bar chip and the palette.
Radar and the Pipeline each keep their own selection
([0002](decisions/0002-compare-per-screen.md)): a pick on one is not a pick on
the other, and a cover works on the selection of the screen under it
(`listScreenOf` in `routing/paths.ts`).

### Duplicate review

Duplicates (`features/review/`) is a place of its own because it is a queue
with a backlog. The backlog is there most days, so the side bar lists it only
for the person who turns it on, with no count. A sticky toolbar switches between Queue, Paired automatically and
Decided, which lists every verdict newest first, each row's decision first and,
when the person's assistant made it, the mark that says so under it in the same
column, so every row keeps the same columns. Each case shows
a field ledger where identical fields collapse (`ComparisonLedger.tsx`), two
description columns with unique passages marked (`DescriptionComparison.tsx`),
and a fixed decision console (`DecisionConsole.tsx`) answering `d`, `t` and
`n`. A verdict advances to the next pair and offers Undo in a toast.

### Insights views

Insights (`features/statistics/`) opens in its basic view: the Overview,
Hiring, Compensation, Skills and Pipeline tabs, each with the panels a weekly reader
needs (the window's motion and top skills, who hires and where, posted pay
at the person's level with every company hiring there, and how far the
person's own applications got). The
Advanced view switch
in the page header adds the other three tabs (Pace, Levels and Stock) and every
other panel; a tab passes `advanced` down to the panels the basic view leaves
out. Insights lists no roles: each company on Hiring, a chart bar or a row of
its full list, opens the Board narrowed to that company (`/?company=`), and
Back returns to Hiring.

The Pipeline tab (`FunnelPanel.tsx`, `GET /api/applications/funnel`) counts
the person's own applications, not the radar's roles, so the scope and the
window do not apply to it. It leads with how many applications there are,
open and ended, then one table of every stage in the board's order: how many
applications reached it, how many are there now, the typical (median) time the
ones that left it spent there and how many that is over, and how many ended
from it, by ending. A stage no application reached keeps its row at zero, and
the endings follow under their own heading. An empty pipeline says so, with a
link to the Radar, instead of a table of zeros. It
judges nothing: no target, no rate called good or bad. The counting rules are
[decision 0054](decisions/0054-an-application-is-counted-by-its-record.md).

The Pipeline's This week view (`features/applications/WeekReview.tsx`,
`GET /api/applications/week`) is the weekly review, from the same record: the
six days before today and today. Under the week's span, one count per stage
says how many of the week's moves went into it; a count is the moves, not the
roles (the funnel's Reached counts roles), so it is the rows it shows. What
moved lists every move of the week, newest first, and says which moves an
assistant made.
Each move says its day and clock time (`recordMoment`, the year only when it
is not this one) in a column that never wraps, so moves of one role on one day
read in the order they were made.
What did not move lists the roles past Considering, not ended, whose stage
did not change in the week, longest waiting first. What is due lists the open
dated steps due by a week from tomorrow, overdue ones first as Overdue (a step
whose calendar day has passed, by the rule the Board's Overdue filter reads,
`dueState`), and the rounds coming before then. Each row opens its role over the view, as the
other views do, so Back names This week. A section with no rows is not drawn.
A week with none in any section is its span and one line that says so; it
says the same under a filter, which is not why the week is empty, and a stage
that is on keeps its count above the line, as the way to take it off.

It filters as the Pipeline's other views do, in the same row and the same
address (`?q=`, `?only=`, `?show=highlight`, `features/applications/weekFilters.ts`),
found again on arrival as theirs are:
the search, Highlight instead and Reset all while filtering, and the Filters
menu. The menu has two groups, Moved into (the stages the week's moves went
into) and Due (Overdue, Next steps, Interviews), each listing only what the
week holds, and a kind that is on stays listed with none. Each count under the
span is a shortcut to its stage's filter, pressed while it is on and wearing a
×, and a second press takes it off: a stage that is on has no chip once the
counts are drawn, and keeps one while the week is still coming or could not be
read. A due
kind is picked in the menu alone, so it has a chip under the row's hairline,
as every filter of the other views has. A move is of the stage
it went into and a due row of its kind; the kinds that are on add up, as a
notification's categories do, and a role that did not move is of none. Shown
only, a section with no rows left goes, and the stage word of each move left
is lit; highlighted, every row stays, with its section, and the rest fade.

Every day word and day count on the Pipeline that says how long ago something
happened or when something is due counts the reader's calendar days, not
elapsed hours (`daysSince` and `dayOffset` in
`features/applications/board.ts`): just after midnight, a role moved late the
evening before was moved yesterday and has been one day in its stage, on its
card, on its page and in Considering's Saved column, and a clock change does
not add or lose a day. When a card goes quiet or stalls counts the same days. An offer's
expiry is the one count of time left to an instant, so it counts the whole
days to that instant (`deadlineLeft` in `offerView.ts`).

A moving Board card ends in one row that never wraps
(`features/applications/SignalRow.tsx`), and has no row when nothing is set,
so the cards of a column differ in height by their title and that row alone.
Its start holds what waits on the person, each a glyph then its day: on an
Interviewing card a calendar for the round (the one that asks how it went, else
the next, else the first with no day), and at every stage a ring, the tick of Up
next, for the next step. Late reads in the danger ink, within two days in the
text ink, later in the muted ink; a step with no day is the ring alone. Before
the step stands how long nothing has happened, once that is too long: *Gone
quiet 37d* or *Stalled 19d*. No other card states its age. Its end holds the
posting's state, then the priority.

*Gone quiet* and *Stalled* are quick filters too, and a card says one exactly
when that filter finds it, with the days the filter counted (`lullOf` in
`features/applications/board.ts`;
[decision 0069](decisions/0069-gone-quiet-is-the-companys-silence.md)). The
stage says whose move it is, so a role is never both:

| | Gone quiet: the company's move | Stalled: the person's move |
|---|---|---|
| Stages | Applied 14 days, Interviewing 7 | Researching 14 days, Offer 3 |
| Counts from | The last contact (`last_contact_at`), whatever the person has edited since | The last thing done to the role (`last_activity_at`) |
| Not while | A round is booked or waits for its outcome | A step or a round is still to come |

The quiet reminder in Notifications uses the same contact and days, and leaves
out a role with a follow-up date, which has a reminder of its own.

- A row too narrow for its words gives them up whole, never a line or half a
  glyph: an interview's hour first, then the least pressing signal's words
  (`fitSignals` in `cardSignals.ts` holds the order). The last one speaking may
  end in an ellipsis.
- The words behind a glyph open in a `Tip` under the pointer: every open step,
  the rounds, the posting's state, the day of the last contact or touch. The card's title link covers
  the row, so a press on a signal opens the role and a drag from one carries the
  card; no signal is a stop for the keyboard, and a screen reader hears each one
  whole.

A Board card whose posting closed says so with a crossed circle, or, when its
company changed careers pages, with a forward arrow (Moved where the new posting
is linked to it, May have moved where only the title matches), and one nobody
checks any more with a struck eye (`cardNoticeKind` in
`features/applications/postingNotice.ts`). The closing is in the danger ink only
in Considering and Researching, while the person could still have applied; after
that it is news, in the muted ink. An ended card keeps its one line, how it ended
and at which stage, with the same glyph at its end. The card is otherwise drawn as every other card, in every column, Rejected or closed
among them: the same edge at rest, under the pointer, in focus, carried and
landed.

The posting's Details say Closed in the danger ink, the ink of an overdue step,
for a role in the pipeline or outside it. Open, and Closed on a posting whose
role moved to the company's new careers page (`moved` on the role's read), stay
in the ink of the other facts.

Every Insights figure counts a role listed in several places once
(`db/queries/jobs.insights_role_conds`), a place filter takes it when any of
those places matches, and so do the daily rollups written for later views:
skills named, pay estimates and posted pay. Compensation shows the roles open
now and draws no pay over time: the daily pay rollups keep building, and a
chart over them waits until there is enough history to compare like with like.

Compensation leads with posted base salary for one country and level
([pay.md](pay.md#posted-pay-on-insights)): the typical range as its figure,
the middle half and the share of checked roles posting a range as its tiles,
and a Country and a Level picker kept in the link (`?country=&level=`), which
answer only this tab, so a switch to another tab leaves them behind. It
opens on the US and the person's first level with a figure; a level picked
stays picked in another country, which then says it has no range there. A
level below the minimums shows its counts and what a figure needs, never a
figure. A panel lists every level of the country with its typical range, the
person's levels tagged, and the roles with no placed level said once below
the levels. The advanced view adds every posted range of the country
(`PayBands.tsx`, in its currency, uncapped, with an employer picker) with that
country's roles left out and why, and who states pay by level.

Under the hero, the company table (`PayTable.tsx`,
`GET /api/statistics/pay-table`) answers which companies to target: one row per
company hiring at the picked level in the picked country, the posted range
first. The row shows the median low to the median high of the company's own
distinct ranges, a strip drawing them against the level's typical range and the
same ranges as text, how many of its checked roles post one where some do and
some do not, its open roles at that level, and the equity its employer states (the Stock tab's words: the stock
type, how it vests, no equity, or cash or equity). Where a company posts no
range the cell says why, by its own reason, and the estimate column holds that
company's estimate: a base for the level and its disciplines, or a total named
by the rung it reads. An estimate never fills the posted cell and never sets the
order; a company that posts no range follows by open roles. Outside the US the
estimate column goes, with one line saying estimates read US pay only. The
company name opens the Board narrowed to it; the open-roles figure is not a
link, since the Board shows every level. A skill filter narrows the table
alone, offering the skills at least three of its roles name, and the roles with
no placed level are counted in one line below it. The table shows 20 rows with
Show all, a line counting the companies it hides that post no range, and a find
box that searches every row. The advanced view adds posted pay by discipline
within the level: every discipline at once, the picked one tagged, those
withheld named in one line with the rule each misses, and a line saying a gap
also reflects which companies hire each discipline.

The window switch shows only on the tabs whose figures it moves (Overview and
Pace), and offers only the windows the history covers: a scope's history starts
with the read after which one of its companies was known, by the rule that dates
a posting's arrival (`GET /api/statistics/history`,
`db/queries/insights.history_since`). A window
as long as the history or longer would show the figures of all time, so it is
not offered, a saved link to it reads as all time, and with fewer windows than
two the switch does not show. All time reads "since 3 Nov (8 days)", never as a
window it does not fill. Overview and Pace call a window's openings Opened:
New is the Board's 2-day rule. Hiring counts new and closed over the same 2
days, so a company's "+3 −1" is one stretch of time. Pace's two age charts
count a role whose start is unknown on the plain line under the bands ("Age
unknown: 18"), never in "< 1 week". A company's time posted stays blank until 5
of its closed roles have a known start, the column shows once one company has
one, and its info button says so. Pace's company table keeps every company that
opened or closed a role in the window, so its columns add up to the tiles.

Turning the advanced view on asks in a dialog until the person says yes; the
answer is kept on this device (`insightsView.ts`), so turning it off and on
again asks nothing. A link to an advanced tab opens it in the basic view with a
line offering the rest, and the tab leaves the bar once the person moves on. A
figure that tells no reader anything is removed, not moved to the advanced view
([0004](decisions/0004-insights-answers-a-question.md)).

The Stock tab (advanced) shows each company's typical total compensation as
base, bonus and equity share. Under each figure a chip says where it comes
from (posted, company rule, measured, estimated, mixed), and one help mark on
the Company column, which stays in view when a phone scrolls the table
sideways, explains the chips. The equity column names the stock type and
the vesting schedule the company states; "No bonus" and "No equity" stand for
a company's own rule of none, never for an unknown or estimated zero. Companies whose people choose the
cash and equity mix have their own table with a total and no split, and a line
under the tables counts the roles left out, with each reason behind a help
mark. One search under the chart narrows every table to the companies it
names; a table with none is hidden, and the hero and chart stay the whole
market's. The slider moves only the equity part of listed companies
(docs/pay.md, "The Stock tab").

Under the chart, the offer block (`OfferCalculator.tsx`) takes the person's own
offer as a short run of questions, one at a time, each beside a small chart of
the four years that fills in as answers arrive. The questions and their order
are `offerSteps.ts`: the company, base, then stock, so the chart means something
after two answers; then only what this offer needs: the strike for options,
today's price for a listed grant in shares, the valuation at a private company,
the vesting schedule, the bonus and the sign-on. A rule the company states is
never asked: no bonus question where it pays none, no schedule or price where
each person picks their own cash and stock split. A schedule the company states
is asked as yes or no; where it states none, the first preset is even, and an
unanswered schedule is even, labelled assumed. A company typed in by hand
asks a price per share in place of a valuation. Next on an empty answer says
what it needs and stays. Back, and Finish later, keep every answer given.

The block has three states. Before the first answer it is the first question.
With questions left it folds to one line, how many are answered and Continue.
Once finished it shows the title, each answer as a chip (pressing one opens that
question alone, with Done and Cancel; a company rule is a chip that does not
press), the four-year total, the bars with a legend, the slider, and the years
as a table under "Show the table" for exact figures and screen readers. A chip
says where a figure comes from when it is not simply the person's: typical,
stated by the company, estimated, assumed, or the last close. "Start from this"
on any table row starts a finished offer from that package, with Undo; its
figures read as typical until the person answers them, and "Use my figures"
walks those questions. A
listed grant in shares offers the last close the prices job stored, with its
date, while a price key is saved; otherwise the person types the price, with a
link to Settings › Plugins › Stock prices. At a private company the valuation
question takes the valuation the grant was priced at and one to test, per share
or for the company with its share count, or "I don't know", which keeps the
equity at its grant valuation with a line that it cannot be sold until the
company lists or runs a tender. A valuation also fills an "At your valuation"
column in the private companies table.

Every answer is kept in the local database through `/api/profile/offer`
(`pay.md` "The offer"), never in the browser, and shows as "Entered by you" with
its date. Each answer shows at once and is sent in order; a save that fails says
so and leaves the answer on screen. Clear forgets the offer and keeps the
valuations the private table reads.

## Which tests enforce what

Unit gates (`npm run test:unit`) are under `dashboard/src/`; UX specs
(`npm run test:ux`) are under `dashboard/tests/ux/`.

| Rule | Gate |
|---|---|
| Contrast, the light accent's chroma band, the rail's chosen view, type ramp, control label weight, decor on glyphs only, display rank, whisper recipe, materials restate no token | `design/tokens.test.ts` |
| Control heights, rhythm px, heading line-height | `design/geometry.test.ts` |
| Card inset steps | `design/card-inset.test.ts` |
| Sans weight roles; loaded mono weights | `design/sans-weights.test.ts`, `design/font-weights.test.ts` |
| Literal colours only fall | `design/literal-colours.test.ts` |
| Rhythm literals per sheet only fall | `design/rhythm-literals.test.ts` + `rhythm-literals-baseline.json` |
| The card recipe, the uppercase label and a `Button`'s paint or size are written only by their owners | `design/card-recipe.test.ts`, `design/label-recipe.test.ts`, `design/button-paint.test.ts`, each with its `*-names.json` |
| The type table matches `tokens.css`; every shared class the primitive tier names is in its sheet, every component `ui/index.ts` exports is named here, and a class a shared `design/` sheet styles is named here or listed as not yet named | `design/type-doc.test.ts`, `design/primitive-doc.test.ts` + `shared-classes-unnamed.json` |
| Hand-rolled UI markers, extinct tokens, click targets | `test/ratchet.test.ts` + `ratchet-baseline.json` |
| Button classes outside `src/ui/` | `test/control-inventory.test.ts` + `control-inventory-baseline.json` |
| No router `Link` wears `ui-btn` classes by hand | `test/ratchet.test.ts` |
| No other tag wears `ui-btn` with a variant or size by hand; one that can be neither primitive asks `buttonClasses()` | `design/button-paint.test.ts` + `button-paint-names.json` |
| Primitive states not repainted | `design/primitive-states.test.ts` |
| Chosen and on states; the invalid field's edge | `design/state-grammar.test.ts`, `state-grammar.spec.ts`, `welcome.spec.ts`, `companies.spec.ts` |
| Focus ring | `design/focus-ring.test.ts`, `focus-ring.spec.ts`, `combobox-cursor.spec.ts` |
| A link that sends the person to do one thing lands on it: the section at the top of its screen, the control focused, kept there while a card above loads, never moved after the person scrolls; the same screen without a place stays at its top | `routing/landing.test.tsx`, `landing.spec.ts`, `companies.spec.ts` |
| Text selection | `design/selection.test.ts`, `selection.spec.ts` |
| Viewport breakpoint set | `design/breakpoints.test.ts` |
| Overlays pass `app-overlay`; primitives paint their own chrome | `design/settings-doorway.test.ts` |
| Every class selector is rendered somewhere | `design/dead-rules.test.ts` |
| A selector lives in one sheet; keyframes defined once and reachable | `design/one-definition.test.ts` |
| Filter register type grammar, and no boxes in it | `design/filter-grammar.test.ts` |
| Every tab wears `PageHeader`; the Pipeline's is off screen, and Top picks' only in its onboarding; the Radar and Top picks start their title, toolbar and list on one line | `patterns/page-header.test.ts`, `page-header.spec.ts`, `top-picks.spec.ts` |
| The Pipeline's star opens Considering and is chosen with the view on screen; elsewhere its views drop out of it on a resting pointer and push the rail down | `shell/NavRail.test.tsx`, `pipeline-rail.spec.ts` |
| Insights' Pipeline tab lists every stage, one no application reached at zero, and an empty pipeline leads to the Radar; This week lists what moved, waited and is due, drawing only the sections with rows and saying an empty week in one line, each row opening its role over the view, and each move says its day and time, newest first; its counts are moves, each a shortcut to its stage's filter, pressed with its × and no chip, a due kind keeping its chip, and its filters keep the Pipeline's row and address, the kinds that are on adding up; day words count calendar days; an Applied card names its late or close step | `FunnelPanel.test.tsx`, `WeekReview.test.tsx`, `weekFilters.test.ts`, `PipelineToolbar.test.tsx`, `board.test.ts`, `ApplicationTile.test.tsx`, `PipelineSection.test.tsx`, `pipeline-review.spec.ts`, `applications.spec.ts` |
| Rail boundary named once | `patterns/rail-shell.test.ts` |
| Sticky offsets derived, container queries kept | `features/companies/register.test.ts`, `features/opportunities/board-shell.test.ts` |
| Register screens match the rest | `material-parity.spec.ts` |
| Axe in both themes | `a11y.spec.ts` |
| Pay split bar: hatch strength, gaps, forced colours; the split label's help mark | `pay-split-bar.spec.ts` |
| Visible primaries counted | `job-detail.spec.ts`, `profile.spec.ts` |
| The posting's side column stays in view with no scroll of its own and keeps its first rows, folds More like this, and follows the description in one column; the pay panel's small copy grows with the scroll; a section's heading sticks; the bar carries the role; a posting opened from a list has no way to step to another row; the posting ends on two numbered next steps, Tailor your CV then Apply, which leave once it is applied; Apply saves the role first, and opening the hand-off does not; Tailor CV hands over one sentence in the copy control, offers to connect an assistant when none is set up, and offers both when the engine cannot say; the Tailor your CV step opens the hand-off at the step, and the CV under Pipeline, beside the cover letter's page, is added, opened, downloaded and discarded after a question; an application sent twice keeps each send's CV and letter, a replaced draft leaves what went alone, and every send is in Document history, newest first, each under its day and one row at its time, its file names whole at the narrowest side column, and a file that went opens read only and turns to the posting as it read on the day of that send, its headings in steps; the bar's actions end on the text's right edge on a wide window; the next posting turns in place, in one cover, with no loading line | `job-detail.spec.ts` |
| A message on a posting ends on Apply's edge inside the side column, stays readable where the column is narrow beside the rail and follows Apply as the rail folds, spans a phone, and is back at the window's corner on the next screen and on the comparison over the posting | `job-detail.spec.ts`, `applications.spec.ts`, `compare.spec.ts` |
| A CV from a posting to ready to send: the hand-off writes nothing until its sentence is taken, then moves the role with an Undo that puts it back where it was; a draft is reviewed from the posting or the step, chosen, and leaves Apply as the lit step; the reader's head keeps one line | `cv-flow.spec.ts`, `features/applications/DocumentsSection.test.tsx`, `features/applications/usePostingPipeline.test.tsx` |
| On a short, a column-tall and a long text, from the Radar and the Pipeline, with motion on and under reduced motion, the side column folds More like this with the scroll once it is held, after every row has been seen whole, holds at its stop line, shows the pay copy whole whenever it shows, and a short page reaches the end of the pay hand-over | `job-detail-scroll.spec.ts` |
| A posting steps by its box's width alone: frame, columns and type together, the text across its column, the bar, menus and pop-ups at their size, nothing zoomed | `job-detail-steps.spec.ts` |
| The Pipeline block's Stage and Priority read as plain words at rest and frame themselves under the pointer, on focus and while open; the Stage row opens the star's stage menu and moves as it does; a long stage name wraps inside the column; the stage menu has one shape wherever it opens: no heading, no date, group names for a screen reader, names on one edge, keys after them as plain characters, rows standing inside the glass by the corners' difference | `ui/Menu.test.tsx`, `features/applications/StageMenu.test.tsx`, `features/applications/usePostingPipeline.test.tsx`, `applications.spec.ts` |
| A posting that opened with no text reads it once and says so under a running line, offers the posting when the site is slow and Try again when the read failed, and asks nothing when nothing can read it; text that came in leaves its held headings' ground on the page's own pixels | `job-detail.spec.ts`, `features/job-detail/postingText.test.tsx` |
| First-run setup | `routing/setupMode.test.tsx`, `features/scope/walk/Walk.test.tsx`, `features/companies/SetupCompanies.test.tsx`, `welcome.spec.ts` |
| First setup's two ways in and the assistant screen | `features/scope/firstSetup/setupView.test.ts`, `features/scope/firstSetup/FirstSetup.test.tsx`, `first-setup.spec.ts` |
| Top picks offers a pick that arrives while it is open as the list's update, and taking it puts the dot out; the Radar is not offered it | `features/opportunities/picksUpdate.test.tsx` |
| Top picks' Showing: its picks or the hidden picks, each with both voices and Put it back, counted as a list of its own; Passed over lists only the assistant's passes; the end line names Passed over every week; long words, rings and contrast at 1440 and 2000 | `features/opportunities/topPicksHidden.test.tsx`, `features/opportunities/TopPicksScreen.test.tsx`, `top-picks.spec.ts`, `passed-over.spec.ts` |
| Onboarding: the copy control; Top picks' onboarding follows the setup conversation and gives way to the list | `ui/CopyField.test.tsx`, `features/opportunities/setupProgress.test.ts`, `features/opportunities/TopPicksOnboarding.test.tsx`, `top-picks-onboarding.spec.ts` |
| First-run setup magnification: the factor, window units, placed pop-ups, the planet's pointer | `features/scope/setupZoom.test.ts`, `features/scope/welcome/globeDrag.test.ts`, `setup-magnification.spec.ts`, `setup-magnification-webkit.spec.ts`, `setup-magnification-unhinted.spec.ts` |
| The light on Top picks' onboarding has his lantern at the role being read, sends a letter for a pick and for nothing else, follows the pointer before setup, sleeps while the chat is quiet | `patterns/assistantInvite/fieldWalk.test.ts`, `top-picks-onboarding.spec.ts` |
| The light on first setup's assistant screen stands at a company still in reach, nearer the radar with each answer; he follows the pointer under magnification | `features/scope/firstSetup/setupView.test.ts`, `first-setup.spec.ts`, `setup-magnification-webkit.spec.ts` |
| The light in the top bar keeps between the title and the controls at 1024px, moves nothing there and blocks no control; his menu's choices hold after a reload; reduced motion and a page's own scene keep him in his corner | `top-bar-light.spec.ts`, `shell/topBarLight/performer.test.ts`, `shell/topBarLight/TopBarLight.test.ts` |
| The board during and after the first scan | `board-first-scan.spec.ts` |
| The light plays each scene from its sheet, holds one picture under reduced motion and stops in a hidden tab; he walks only when the scan read more companies, and rests between | `ui/Light.test.tsx`, `ui/EmptyState.test.tsx`, `features/opportunities/scanLight.test.ts`, `board-first-scan.spec.ts` |
| Opened by its address, the Workspace's side column is drawn where it stays, whenever its code arrives: the stage and the CV's page never move from under a press | `job-detail.spec.ts`, `features/applications/usePostingPipeline.test.tsx` |
| A role's interview rounds stand in the order added, whatever their days: a round with no day yet says so in its place, has no calendar file and is on no day of Up next, and its card says so; the next round to come leads and ticks its own preparation from the role's skills, comp band and company, its notes starting from the round before it, while each later round is one line with its day; a new day keeps a round where it was; a round behind the person asks how it went above the fold until answered; the rounds with an outcome fold under one line that counts them, absent with none, and open newest first, each with its outcome as a mark named for assistive technology, its day and time (an all-day round as its day and "all day", another year's with its year) and its name wrapping inside the column; no round is numbered | `features/applications/WorkspaceInterviews.test.tsx`, `features/applications/Workspace.test.tsx`, `features/applications/roundPrep.test.ts`, `interview-rounds.spec.ts`, `applications.spec.ts` |
| A proposed change to a role's rounds (a new round, a new date, a cancellation), from a recruiter's mail the person's assistant read or an invite in their calendar, stands over the rounds with where it came from and why; only Accept or Not now acts on it, and either takes it off the page; History names a round a proposal or the calendar changed, and where the change came from | `features/applications/WorkspaceInterviews.test.tsx`, `features/applications/usePostingWorkspace.test.tsx`, `features/applications/ActivityFeed.test.tsx`, `features/applications/pageRules.test.ts`, `round-proposals.spec.ts` |
| A Board card whose posting closed wears the same border and outline as an open card in its column, in both themes, and says so with its glyph on a moving card and an ended one | `applications.spec.ts` |
| A Board card's signals stand on one row of one height at the narrowest column, in every language, and a card with nothing set has none; a crowded row gives up its words in order and keeps every glyph; a signal's words open under the pointer, a press on one opens the role and a drag from one moves the card | `features/applications/cardSignals.test.ts`, `features/applications/ApplicationTile.test.tsx`, `board-signals.spec.ts` |
| The posting's Status says Closed in the ink of an overdue step, saved or not, and keeps the plain ink when it is open or its role moved to a new careers page | `applications.spec.ts`, `job-detail.spec.ts` |
| A role whose company changed careers pages reads as moved on its Board card and its page, never as closed, and its page opens the new posting; one only the title matches reads as may have moved | `features/applications/postingNotice.test.ts`, `features/applications/PostingWorkspace.test.tsx`, `features/applications/filters.test.ts`, `applications.spec.ts` |
| Duplicates' Decided rows keep the same columns whoever decided; the assistant's mark stands under the decision, at 1440 and 960 wide | `review.spec.ts` |
| A badge is as wide as its content and padding, the same on both sides, on every screen and in a column, a grid or a row that stretches; one a caller widens keeps its content centred | `badge-tones.spec.ts` |
| A moved card, a finished step or a folded list moves by transform, opacity and box-shadow only, from where it was drawn to where it rests under any zoom, leaves nothing moved, and never makes a second tick wait; a second press of a fold lands at once; under reduced motion it is a cut to the same end and the same focus | `ui/motionPlay.test.ts`, `boardTravel.test.ts`, `rowMotion.test.ts`, `applications.spec.ts` |
| A changed filter on the Radar keeps its rows and their head where they stand until its answer comes, with no loading rows; its rows are inert while it reads; rows that stay slide, rows that leave fade as copies in their own shape, even into an empty answer, and never count as rows, new ones rise in turn; a scroll between the reads moves nothing; under reduced motion it is a cut; the first read's loading rows wear the list's real head | `hooks/useAsyncResource.test.tsx`, `features/opportunities/useBoardController.test.tsx`, `patterns/jobs/useListGlide.test.ts`, `board-filters.spec.ts` |
| Settings › AI shows loading while Top picks settings are read and offers Try again if the read fails. A successful read before setup leaves the card hidden. Once set up, the card shows the switch, status and daily limit from 1 to the most the engine takes, and asks before Remove. Long text, rings and contrast are checked at 1440 and 2000 | `features/intelligence/TopPicksCard.test.tsx`, `top-picks-settings.spec.ts` |
| Settings › AI lists what the person told their assistants whenever anything is kept, with or without Top picks: the words, when ("or earlier" where the day is not known), who wrote them down, the role they came up on (a link while its posting is there), a pin, and earlier wordings behind a disclosure. A forgotten entry is marked and offers only Restore and Delete. Correct edits in place, marks more than the route takes instead of cutting it, and keeps what was typed when a save fails or the entry is gone. Delete and Delete all ask first and send nothing on Cancel. Remove on the Top picks card deletes the list only with its own tick, off until set and drawn only while something is kept. Long words wrap at 375, 1440 and 2000; contrast is checked in both themes | `features/intelligence/ToldCard.test.tsx`, `features/intelligence/TopPicksCard.test.tsx`, `features/intelligence/IntelligenceSection.test.tsx`, `told-settings.spec.ts` |
| What all apps get and one app's own dialog say, under Progress and notes, Profile and Keeping findings, what each includes that its name does not say; the line spans the grid on a phone too, and describes its row's choices | `features/intelligence/IntelligenceSection.test.tsx`, `told-settings.spec.ts` |
| The Top picks card says where the checks look (roles, levels, places, work modes, the open roles they let through) and whether that follows or differs from the Radar's filters. Change opens a dialog over the same four filters: each change is counted with a dry run before Save, a filter left with nothing chosen (an unknown level alone counts as none) blocks Save and sends nothing, a save offers Undo, and values changed elsewhere meanwhile are read again with the reason said. The dialog fits 1440 and meets contrast in both themes | `features/intelligence/TopPicksScope.test.tsx`, `features/intelligence/topPicksScopeModel.test.ts`, `top-picks-settings.spec.ts` |

Baselines move only downward. When a gate fails, change the code.
