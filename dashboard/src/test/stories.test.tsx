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

  const modulesWithComponents = [...valueExports()]
    .filter(([, names]) => names.some((n) => /^[A-Z]/.test(n)))
    .map(([module]) => module)
    .sort();

  it("can see the barrel's modules at all", () => {
    expect(modulesWithComponents.length).toBeGreaterThan(25);
  });

  it("names a module with no stories beside it", () => {
    const missing = modulesWithComponents.filter((module) => !existsSync(join(UI, `${module}.stories.tsx`)));
    expect(missing, `no ${missing.join(".stories.tsx, ")}.stories.tsx — every primitive the tier exports gets one`).toEqual([]);
  });
});
