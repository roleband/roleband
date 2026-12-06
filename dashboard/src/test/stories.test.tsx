import { readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { composeStories, setProjectAnnotations } from "@storybook/react";
import preview from "../../.storybook/preview";

/* The workbench, held to the same gate as everything else.
 *
 * Storybook itself runs nothing in CI, and a story only pays for itself while
 * it still renders: a prop renamed under a story leaves a page that throws
 * where a person went to LOOK at the component, which is the worst place to
 * find a break. These two checks are the whole contract, and they cost one
 * jsdom suite rather than a second browser runner.
 *
 * 1. Every story renders under the real preview (its decorators, its
 *    providers, the app's copy runtime).
 * 2. Every primitive the tier exports has a workbench entry, so the catalogue
 *    `docs/ui.md` describes stays complete without anyone remembering to.
 */

const UI = join(dirname(fileURLToPath(import.meta.url)), "../ui");

/* `definePreview` returns the CSF4 preview object; `.composed` is the plain
 * annotations (its addons already merged in) that portable stories take. */
setProjectAnnotations(preview.composed);

afterEach(cleanup);

type StoryModule = Record<string, unknown> & { default: unknown };

const modules = import.meta.glob<StoryModule>("../**/*.stories.tsx", { eager: true });

describe("every story renders", () => {
  const paths = Object.keys(modules).sort();

  it("finds the story files", () => {
    // Guards the glob, not the stories: a pattern that stops matching would
    // turn every assertion below into a suite that passes for free.
    expect(paths.length).toBeGreaterThan(20);
  });

  for (const path of paths) {
    const composed = composeStories(modules[path] as Parameters<typeof composeStories>[0]);
    const names = Object.keys(composed);

    it(`${path} declares at least one story`, () => {
      expect(names.length).toBeGreaterThan(0);
    });

    for (const name of names) {
      it(`${path} — ${name}`, () => {
        const Story = composed[name as keyof typeof composed] as React.ComponentType;
        expect(() => render(<Story />)).not.toThrow();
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
