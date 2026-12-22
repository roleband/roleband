/* The workbench's accessibility floor: every story, in both themes.

   `tests/ux/a11y.spec.ts` runs this scan over the app's screens, and the UI
   contract it answers asks for "axe both themes". This file runs the same
   scanner over the primitives one at a time, which is where a contrast or a
   name fault is cheapest to fix and most expensive to leave: every screen
   inherits whatever a primitive does. A screen sweep cannot stand in for it,
   because a screen shows one state of a control, while the workbench holds the
   states nobody has routed to yet (a disabled icon button, a badge of four
   digits, an option whose label is longer than its field).

   Automated rules catch roughly a third of what matters, the same third as
   there: not focus order, not whether a live region announces. This is the
   floor, not the ceiling.

   The build has to exist first; `npm run build-storybook` writes it. */

import { globSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const BUILD = join(dirname(fileURLToPath(import.meta.url)), "../../storybook-static");
const INDEX = join(BUILD, "index.json");

type Entry = { type: string; id: string };

/* The stories the build holds, read from its own index rather than listed
   here: a list that has to be edited beside the stories goes stale, and a
   story missing from it would be a story nothing scans.

   Stories only. A docs page renders many of them at once inside Storybook's
   own template, so a finding there names the template's outline as often as a
   component's, and every story on it is scanned on its own anyway. */
function stories(): Entry[] {
  let source: string;
  let built: number;
  try {
    source = readFileSync(INDEX, "utf8");
    built = statSync(INDEX).mtimeMs;
  } catch {
    throw new Error(`no story index at ${INDEX}: run \`npm run build-storybook\` before this suite`);
  }
  /* Every assertion below describes the build, so a build older than what it
     was built from describes a tree that no longer exists, and passes. The
     inputs are the stories, the components and sheets they render, and the
     preview itself. CI builds in the step before this one, so this is a local
     guard. */
  const DASHBOARD = join(dirname(fileURLToPath(import.meta.url)), "../..");
  const inputs = [
    ...globSync("src/**/*.{ts,tsx,css}", { cwd: DASHBOARD }),
    ...globSync(".storybook/*.{ts,tsx}", { cwd: DASHBOARD }),
  ];
  const stale = inputs.filter((path) => statSync(join(DASHBOARD, path)).mtimeMs > built).sort();
  if (stale.length) {
    throw new Error(
      `the workbench build is older than ${stale.length} of the files it is built from, ` +
        `${stale.slice(0, 3).join(", ")} among them: run \`npm run build-storybook\` again`,
    );
  }
  const entries = Object.values(JSON.parse(source).entries as Record<string, Entry>);
  const found = entries.filter((entry) => entry.type === "story").sort((a, b) => a.id.localeCompare(b.id));
  /* The tripwire for the reading itself: an index whose shape changed would
     leave a suite that scans nothing and passes. */
  if (found.length < 100) {
    throw new Error(`the story index holds ${found.length} stories; the workbench has far more`);
  }
  return found;
}

/* The app's scanner, over the whole document and not the story's root.
   `Overlay` renders through a portal into `document.body`, so every dialog,
   sheet, cover and popover is outside `#storybook-root`: a scan scoped to the
   root reads an empty wrapper for exactly the primitives whose contrast and
   names matter most.

   The cost of the whole document is that axe's page-level rules now apply to
   `iframe.html`, which is Storybook's page rather than the app's: a story is
   not a screen and has no main landmark or first heading. Those two findings
   are moderate, so the severity filter below leaves them where it leaves them
   on a screen. */
const scan = (page: Page) => new AxeBuilder({ page }).analyze();
type ScanResult = Awaited<ReturnType<typeof scan>>;

/* The same two filters the screen sweep uses, so a primitive and a screen are
   held to one standard. */
const seriousProblems = (result: ScanResult) => result.violations.filter((v) =>
  v.impact === "serious" || v.impact === "critical");
const outlineProblems = (result: ScanResult) => [...result.violations, ...result.incomplete].filter((v) =>
  v.id === "heading-order" || v.id === "aria-prohibited-attr");
const named = (violations: ScanResult["violations"]) =>
  violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("; ")}`);

test.use({ contextOptions: { reducedMotion: "reduce" } });

/* What Storybook last said about a finished story, on the channel its own
   panels listen to; nothing until the first one finishes. */
type Finished = { storyId: string; status: string };
const finished = (page: Page) => page.evaluate(() => {
  const channel = (window as unknown as { __STORYBOOK_ADDONS_CHANNEL__?: { last(event: string): Finished[] | undefined } })
    .__STORYBOOK_ADDONS_CHANNEL__;
  return channel?.last("storyFinished")?.[0];
});

const STORIES = stories();

for (const theme of ["dark", "light"] as const) {
  for (const story of STORIES) {
    test(`${story.id}: accessible contrast, heading order and names (${theme})`, async ({ page }) => {
      /* `a11y.manual` keeps `addon-a11y` from running a scan of its own as the
         story renders: two axe runs in one page collide ("Axe is already
         running"), which under parallel load fails tests that have nothing
         wrong with them. A URL global, so the panel a person opens still scans
         by itself; this only quiets it for the run that brings its own axe. */
      await page.goto(
        `/iframe.html?viewMode=story&id=${encodeURIComponent(story.id)}&globals=theme:${theme};a11y.manual:!true`,
      );

      /* The theme comes from the toolbar global, which the preview's decorator
         writes to the document element. Asserted, not assumed: without this a
         broken global would scan the dark palette twice and report both
         themes green. */
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      /* Storybook says on the body which of the two it did: `sb-show-main`
         once the story rendered, `sb-show-errordisplay` when it threw. Both
         are asserted, because a story that throws in a browser is invisible to
         the jsdom gate, and because the root's own children are no signal: the
         preview's toast host is always one of them, portal or not. */
      await expect(page.locator("body")).toHaveClass(/\bsb-show-main\b/);
      await expect(page.locator("body")).not.toHaveClass(/\bsb-show-errordisplay\b/);
      /* A story about something that opens opens it after it has rendered, in
         its `play` step: a scan before that ends reads a closed button and
         passes. A step that failed is an error here, and shows nowhere else. */
      await expect.poll(() => finished(page)).toMatchObject({ storyId: story.id, status: "success" });
      await page.evaluate(async () => {
        await document.fonts.ready;
        await new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
      });

      const result = await scan(page);
      expect(named(seriousProblems(result))).toEqual([]);
      // Moderate and incomplete, so the severity filter above does not cover them.
      expect(named(outlineProblems(result))).toEqual([]);
      /* The floor a rendered story clears by a wide margin (the lowest in the
         workbench is 17): a scan that reached nothing reports a handful. */
      expect(result.passes.length, "axe reported too few passing rules; it scanned nothing").toBeGreaterThan(10);
    });
  }
}

/* Positive controls for the scanner, scoped the way the sweep scopes it: a
   sweep that cannot fail is a sweep that proves nothing. */
test("the scan rejects unreadable text inside a story", async ({ page }) => {
  await page.setContent('<div id="storybook-root"><p style="color:#eee;background:#fff">Contrast control</p></div>');
  const contrast = seriousProblems(await scan(page)).find((v) => v.id === "color-contrast");
  expect(contrast?.impact).toBe("serious");
  expect(contrast?.nodes.some((node) => node.html.includes("Contrast control"))).toBe(true);
});

test("the scan rejects skipped headings and names on elements without roles", async ({ page }) => {
  await page.setContent('<div id="storybook-root"><h1>Primitive</h1><h3>Skipped</h3><div aria-label="Wrong name">Body</div></div>');
  expect(outlineProblems(await scan(page)).map((v) => v.id).sort()).toEqual(["aria-prohibited-attr", "heading-order"]);
});
