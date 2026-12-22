import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { composeStories, setProjectAnnotations } from "@storybook/react";
import preview from "../../.storybook/preview";
import { rules } from "../design/cssRules";

/* The workbench, held to the same gate as everything else.
 *
 * A story only pays for itself while it still renders: a prop renamed under a
 * story leaves a page that throws where a person went to LOOK at the component,
 * which is the worst place to find a break. These checks are the half that
 * needs no browser. The other half is the `workbench` job of `dashboard.yml`,
 * which builds the static copy and scans every story with axe in both themes
 * (`tests/workbench/a11y.spec.ts`).
 *
 * 1. Every story renders under the real preview (its decorators, its
 *    providers, the app's copy runtime), and the step that opens it finds what
 *    it presses.
 * 2. Every primitive the tier exports has a workbench entry, so the catalogue
 *    `docs/ui.md` describes stays complete without anyone remembering to.
 * 3. Every class a primitive's sheet styles is drawn by some story, so a new
 *    look, or a panel no story opens, is not missing from what a person and
 *    the axe sweep can see.
 */

const UI = join(dirname(fileURLToPath(import.meta.url)), "../ui");

/* `definePreview` returns the CSF4 preview object; `.composed` is the plain
 * annotations (its addons already merged in) that portable stories take.
 *
 * The accessibility addon scans a story after it renders. It is kept off here:
 * jsdom draws nothing, so the scan belongs to the browser sweep. */
setProjectAnnotations([preview.composed, { initialGlobals: { a11y: { manual: true } } }]);

type StoryModule = Record<string, unknown> & { default: unknown };

const modules = import.meta.glob<StoryModule>("../**/*.stories.tsx", { eager: true });

interface Composed {
  run: (context: { canvasElement: HTMLElement }) => Promise<void>;
}

const shown = new Map<Composed, Promise<Set<string>>>();

/** Renders a story as a person arrives at it, its `play` step included, and
 *  answers the classes it draws. The whole document is read, not the story's
 *  own box: an overlay is drawn at the end of the page. Each story runs once,
 *  whichever check asks first. */
function show(Story: Composed): Promise<Set<string>> {
  const before = shown.get(Story);
  if (before) return before;
  const run = (async () => {
    const canvasElement = document.body.appendChild(document.createElement("div"));
    await Story.run({ canvasElement });
    const drawn = new Set([...document.querySelectorAll("[class]")].flatMap((el) => [...el.classList]));
    canvasElement.remove();
    return drawn;
  })();
  shown.set(Story, run);
  return run;
}

const composedIn = (path: string) =>
  composeStories(modules[path] as Parameters<typeof composeStories>[0]) as unknown as Record<string, Composed>;

const catalogue = Object.keys(modules).sort().map((path) => [path, composedIn(path)] as const);

describe("every story renders", () => {
  it("finds the story files", () => {
    // Guards the glob, not the stories: a pattern that stops matching would
    // turn every assertion below into a suite that passes for free.
    expect(catalogue.length).toBeGreaterThan(20);
  });

  for (const [path, composed] of catalogue) {
    const names = Object.keys(composed);

    it(`${path} declares at least one story`, () => {
      expect(names.length).toBeGreaterThan(0);
    });

    for (const name of names) {
      it(`${path} — ${name}`, async () => {
        expect((await show(composed[name])).size).toBeGreaterThan(0);
      });
    }
  }
});

describe("the primitive tier has a workbench entry for every component", () => {
  /** `export { Button, buttonClasses } from "./Button"` -> ./Button and its
   *  value names. `export type { … }` lines are skipped: a type has nothing
   *  to look at. */
  function valueExports(): Map<string, string[]> {
    const source = readFileSync(join(UI, "index.ts"), "utf8");
    const byModule = new Map<string, string[]>();
    for (const line of source.split("\n")) {
      const match = /^export \{([^}]*)\} from "\.\/([\w-]+)";/.exec(line.trim());
      if (!match) continue;
      const names = match[1].split(",").map((n) => n.trim()).filter(Boolean);
      byModule.set(match[2], [...(byModule.get(match[2]) ?? []), ...names]);
    }
    return byModule;
  }

  /** A component, not a constant: `CountBadge` and `FilePage`, never
   *  `SEARCH_DEBOUNCE_MS` or `RAIL_QUERY`, which have nothing to look at. */
  const isComponent = (name: string) => /^[A-Z][A-Za-z0-9]*$/.test(name) && name !== name.toUpperCase();

  const components = [...valueExports()]
    .map(([module, names]) => [module, names.filter(isComponent)] as const)
    .filter(([, names]) => names.length > 0)
    .sort(([a], [b]) => a.localeCompare(b));

  it("can see the barrel's modules at all", () => {
    expect(components.length).toBeGreaterThan(25);
  });

  it("names a module with no stories beside it", () => {
    const missing = components
      .map(([module]) => module)
      .filter((module) => !existsSync(join(UI, `${module}.stories.tsx`)));
    expect(missing, `no ${missing.join(".stories.tsx, ")}.stories.tsx — every primitive the tier exports gets one`).toEqual([]);
  });

  /* A module's story file is not enough: `Card` exports Card, CardMessage and
   * CardRow, and `FilePage` exports FileDrop too, so a component added to a
   * module that already has stories would otherwise need none of its own. The
   * name has to appear in the file; which story shows it is the author's call,
   * since several of these are args-only entries with no JSX. */
  it("names a component its module's stories never mention", () => {
    const unmentioned: string[] = [];
    for (const [module, names] of components) {
      const file = join(UI, `${module}.stories.tsx`);
      if (!existsSync(file)) continue;
      const source = readFileSync(file, "utf8");
      for (const name of names) {
        if (!new RegExp(`\\b${name}\\b`).test(source)) unmentioned.push(`${module}.stories.tsx: ${name}`);
      }
    }
    expect(unmentioned, `${unmentioned.join("; ")} — every component the tier exports is shown where its module's stories are`).toEqual([]);
  });
});

describe("every look the primitive tier styles is drawn by some story", () => {
  /** Classes no story draws, each with the reason none can. A look that is
   *  merely missing gets a story, not a row here. */
  const UNDRAWN: Record<string, string> = {
    "ui-beacon": "worn by the margin beacons of patterns/jobs, which need a list to stand beside",
    "ui-beacon-count": "the count inside a margin beacon",
    "ui-copy-field-done": "stands for two seconds after a press, and only where the browser allows the clipboard",
    "ui-copy-field-failed": "stands only where the browser refuses the clipboard",
  };

  /** The `ui-` classes a sheet's selectors name. */
  const styledIn = (css: string) =>
    new Set(rules(css).flatMap((rule) => rule.selectors).flatMap((selector) =>
      [...selector.matchAll(/\.(ui-[\w-]+)/g)].map(([, name]) => name)));

  const missingFrom = (styled: Iterable<string>, drawn: ReadonlySet<string>) =>
    [...new Set(styled)].filter((name) => !drawn.has(name)).sort();

  const styled = readdirSync(UI)
    .filter((file) => file.endsWith(".css"))
    .flatMap((file) => [...styledIn(readFileSync(join(UI, file), "utf8"))]);

  const drawnByStories = async () => {
    const drawn = new Set<string>();
    for (const [, composed] of catalogue) {
      for (const Story of Object.values(composed)) for (const name of await show(Story)) drawn.add(name);
    }
    return drawn;
  };

  it("names a styled class no story draws", async () => {
    const missing = missingFrom(styled, await drawnByStories()).filter((name) => !(name in UNDRAWN));
    expect(
      missing,
      `${missing.join(", ")}: styled in src/ui/ and drawn by no story. Add the look to its component's story; ` +
        "a story about something that opens opens it in its `play` step",
    ).toEqual([]);
  }, 30_000);

  it("keeps no exception a story draws, or that nothing styles", async () => {
    const missing = missingFrom(styled, await drawnByStories());
    expect(Object.keys(UNDRAWN).filter((name) => !missing.includes(name))).toEqual([]);
  }, 30_000);

  it("reads a class wherever a selector names it, and finds the one not drawn", () => {
    const css = `
      /* .ui-in-a-comment */
      .ui-x { color: red; }
      .ui-x.ui-x-new:not(:disabled):hover, .panel > .ui-x-part { color: red; }
      @media (max-width: 860px) { .ui-x-narrow { color: red; } }
      @keyframes ui-x-in { from { opacity: 0; } }
    `;
    expect(missingFrom(styledIn(css), new Set(["ui-x", "ui-x-part"]))).toEqual(["ui-x-narrow", "ui-x-new"]);
  });
});
