# 0070: A small light with a lantern is the product's icon

## Context

The icon is the one part of the product a person sees all day: in the Mac menu bar, the
Windows notification area and the browser's tab strip. A radar mark there looks like any
other dial, and it can show a state only through a small badge in its corner.

The mark is also drawn by hand in five places, one for each app, page and document that
shows it, and some of its files have no source at all. A correction to one never reaches
the others.

## Decision

- **The icon is a character, Roni: a small warm light who carries a lantern on a pole.** He
  replaces the radar mark in every app. The product keeps its name, and Radar stays the
  name of the main screen.
- **He has one drawing.** `brand/` holds it, with one script that writes every icon file.
  No app, page or document draws him again. Sizes too small for the drawing are set pixel
  by pixel beside it, never shrunk from it. The dashboard's rail and top bar have a smaller
  drawing of him, as able to move as the full one, because at full size he is as tall as the bar.
- **His look is fixed.** Two large dark eyes, coral cheeks, a coral tip, three sparks that
  rise from it, each smaller than the last. In the app icon night blue is behind him. He has
  no mouth.
  A size too small for the sparks leaves them out; the lantern stays in every size, and only
  the Mac menu bar, the Windows notification area and a browser's tab show him without it.
- **In the menu bar and the notification area he is one solid shape, alone,** with his eyes cut out as holes, and as tall
  as the square. Beside a lantern there he is a third of the square and an outline, fainter than
  the icons around him, and the lantern is too small to read.
- **In a browser's tab he is in his colours,** as tall as the square, with no lantern and no tile. A tab
  sits among other sites' coloured icons on a strip of any colour, and one picture reads on all of them.
  The menu bar mark's two sparks stand beside his tip, both in the orange
  of his edge: on a white strip they are faint, but a yellow one is all but lost.
- **The menu bar mark says the state with its shape.** Calm at rest; looking, with short rays
  by his tip, while a scan runs; asleep, lower and with closed eyes, while scans are
  paused or waiting; and an exclamation mark beside him when something needs the person.
  New roles light nothing: they arrive most days, and a mark lit most days says nothing.
- **The Windows notification area says the same states in the same way,** set again for its own
  sizes. Two more signs take the exclamation mark's place there: a cross while the engine is
  stopped, and an arrow down while an update is offered. Windows does not tint an icon, so each
  taskbar theme has files in its own ink.
- **Marks have one ink**, so the system can tint them for a light or a dark bar.
- **He walks, shines and wakes only when work is going on**, and each of those stands for
  something that happened. An empty page gets one movement as it opens, and he lifts the
  lantern while its way out is pointed at. At rest he stays where he is: standing he
  blinks now and then, and asleep only the letters over him drift. While something needs
  the person he does not move at all, and neither does a mark: the one in the menu bar
  changes and then rests. There is never more than one large light on a screen,
  and none beside an error, a closed role or a rejection.
- **In the dashboard's top bar he plays.** Only there does he move for no reason but company:
  he jumps over from his corner now and then, walks, hops, swings the lantern, trips, and goes
  home. Most of the time he stands, never does a thing twice running, and never comes near the
  bar's words or controls. What a scan does comes before play. A right click, or a setting,
  has him stand still or go back to being the icon. He plays by default.
- **He stands on the page itself, dark or light,** with nothing around him but his glow. The
  glow shows the page through, and burning glass has amber sides so it holds on white. A
  light page adds a soft shadow under him; on a dark one that would be a hole in his light.
- **A role that lands in his light is a sealed letter,** with a dark edge and a coral seal.
- **His movements are one sheet of frames** for each of his two sizes, drawn from the same source, and every app plays
  those, so he moves alike everywhere.
- **Words call him a light.** The interface says "the icon in the menu bar" and does not
  print his name.

## Consequences

- One change to the drawing reaches every app, and the state is readable without the badge.
- This rules out: showing him behind glass, in a jar or a cage; by a hearth, on logs or on
  a candle; fishing imagery; any restyled or recoloured version of him; and the words fire,
  flame and burn, which next to work mean losing a job or being worn out.
- A new size needs a drawing of its own when a square of the drawing is less than a pixel.
- The script writes each app its files where that app reads them. Files no app reads yet wait
  in `brand/icons/`.
- A person who asked for less motion sees the frame each clip names for that.
- `backend/tests/test_brand_icons.py` draws every file again and fails when a committed one
  differs. It also holds the sizes, the single ink, the lantern in every picture but those three,
  that he is solid there, the difference between states, and that he keeps his place from frame to
  frame.

## Alternatives considered

- **Keep the radar mark.** Nothing to change, but it says little about the state and nothing
  about the product that another dial does not.
- **The light without his lantern, everywhere.** Simpler at small sizes, but a glowing drop with a
  face is a common figure, and the lantern is what makes him this one. The Mac menu bar,
  the Windows notification area and a browser's tab are the exceptions: there being seen comes first.
- **The lantern kept in those marks, with him filled in or held close.** Filled in, he stays small.
  Held close, the mark is wider than the square and the lantern still does not read.
- **One ink in a browser's tab,** dark or white by the browser's setting. A strip that goes against the
  setting, such as a dark theme on a light system, hides it, and in white with two holes he reads as a ghost.
- **The app icon in a browser's tab.** Night blue sinks into a dark strip, and beside his lantern he is
  a third of the square.
- **Shrink one drawing to every size.** No small drawings to keep, but at 16 or 18 pixels
  his eyes and the lantern blur into a smudge.
- **A window of night around him on a light page.** His glow is stronger in it, but it is the
  darkest thing on the page, so it takes the eye before the state and the one main action,
  and it reads as a piece of another app.
- **A paper plane for a role.** Pale and pointed, it reads as a mouse pointer.
- **Keep him still in the dashboard's corner.** Quieter, but it leaves the liveliest part of the
  product a picture. The risk is a distraction at the top of every page, which the long pauses,
  the choice on him and reduced motion answer.
- **Animate him in each app's own code.** Smoother, but the web and the Mac would each hold a
  copy of him, and he is made of whole squares, which smooth motion blurs.
- **Draw the files when each app is built.** Nothing generated to commit, but every build
  would need the script, and a change to an icon would not show in a review.
