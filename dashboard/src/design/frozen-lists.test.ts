import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import { FROZEN, findBase, grewSince, showAt } from "./frozenLists";
import { SRC } from "./recipes";

/* FROZEN LISTS ONLY SHRINK, AGAINST THE MERGE BASE.
 *
 * Each list's own gate holds it to the tree it runs on, which a change that
 * adds a name and its copy in one commit satisfies. This compares every frozen
 * list and baseline with the version at the merge base with `origin/main` and
 * fails on anything that grew, by name. CI checks out with full history so the
 * base is there; a checkout without it (a copy with no `.git`) skips the
 * comparison locally and fails in CI.
 */

const names = (...list: string[]) => JSON.stringify(list);
const counts = (value: object) => JSON.stringify(value);

describe("grewSince", () => {
  it("passes a list that shrank or stayed", () => {
    expect(grewSince("names", names("a", "b"), names("a"))).toEqual([]);
    expect(grewSince("names", names("a"), names("a"))).toEqual([]);
    expect(grewSince("counts", counts({ "x.css": 5 }), counts({ "x.css": 3 }))).toEqual([]);
    expect(grewSince("counts", counts({ "x.css": 5, "y.css": 1 }), counts({ "x.css": 5 }))).toEqual([]);
  });

  it("names the entry that was added to a list of names", () => {
    expect(grewSince("names", names("a"), names("a", "b"))).toEqual(["b (new)"]);
  });

  it("names the counter that was raised, and the sheet that came in", () => {
    expect(grewSince("counts", counts({ "x.css": 3 }), counts({ "x.css": 4 }))).toEqual(["x.css: 3 -> 4"]);
    expect(grewSince("counts", counts({ "x.css": 3 }), counts({ "x.css": 3, "new.css": 2 }))).toEqual(["new.css: 2 (new)"]);
    expect(grewSince("counts", counts({ "x.css": 3 }), counts({ "x.css": 3, "new.css": 0 }))).toEqual([]);
  });

  it("reads nested counters by their path", () => {
    const base = counts({ "features/a": { "plural-ternary": 1 } });
    const head = counts({ "features/a": { "plural-ternary": 2 }, "features/b": { "recased-copy": 1 } });
    expect(grewSince("counts", base, head)).toEqual(["features/a > plural-ternary: 1 -> 2", "features/b > recased-copy: 1 (new)"]);
  });

  it("does not fire on a rename or a move that removes the old entry", () => {
    expect(grewSince("names", names("old/Sheet.css :: .a"), names("new/Sheet.css :: .a"))).toEqual([]);
    expect(grewSince("counts", counts({ "old.css": 4 }), counts({ "new.css": 4 }))).toEqual([]);
    expect(grewSince("counts", counts({ "old.css": 4 }), counts({ "new.css": 5 }))).toEqual(["new.css: 5 (new)"]);
  });

  it("fires when a rename also adds one more", () => {
    expect(grewSince("names", names("a"), names("b", "c"))).toEqual(["b (new)", "c (new)"]);
    expect(grewSince("names", names("old/Sheet.css :: .a"), names("new/Sheet.css :: .a", "new/Sheet.css :: .b")))
      .toEqual(["new/Sheet.css :: .b (new)"]);
  });

  it("does not let a fixed entry pay for an unrelated new one", () => {
    // One offender fixed, another admitted: the totals balance, the names do not.
    expect(grewSince("names", names("a.css :: .fixed", "a.css :: .kept"), names("a.css :: .kept", "b.css :: .fresh")))
      .toEqual(["b.css :: .fresh (new)"]);
    // A habit cleared in one folder does not make room for another habit elsewhere.
    expect(grewSince("counts", counts({ "features/a": { "literal-copy": 5 } }), counts({ "features/b": { "plural-ternary": 3 } })))
      .toEqual(["features/b > plural-ternary: 3 (new)"]);
    // The same habit, its folder renamed, is a move.
    expect(grewSince("counts", counts({ "features/a": { "literal-copy": 5 } }), counts({ "features/b": { "literal-copy": 5 } })))
      .toEqual([]);
    // A retired import edge never pays for a new one.
    const config = (file: string) => `export const LEGACY_EDGES = [\n  { file: '${file}', imports: 'src/api', why: 'old' },\n]\n`;
    expect(grewSince("edges", config("src/a.ts"), config("src/b.ts"))).toEqual(["src/b.ts imports src/api (new)"]);
  });

  it("reads the rows of LEGACY_EDGES", () => {
    const config = (rows: string) => `const x = [1];\nexport const LEGACY_EDGES = [${rows}]\n\nexport default [];`;
    const row = (file: string) => `\n  { file: '${file}', imports: 'src/api', why: 'old' },`;
    expect(grewSince("edges", config(""), config(""))).toEqual([]);
    expect(grewSince("edges", config(""), config(row("src/a.ts")))).toEqual(["src/a.ts imports src/api (new)"]);
    expect(grewSince("edges", config(row("src/a.ts") + row("src/b.ts")), config(row("src/b.ts")))).toEqual([]);
  });
});

describe("the base is read from git", () => {
  const git = (cwd: string, ...args: string[]) =>
    execFileSync("git", ["-c", "user.name=probe", "-c", "user.email=probe@example.test", ...args], { cwd, encoding: "utf8" });

  it("compares a list with its version at the merge base, not with main's tip", () => {
    const repo = mkdtempSync(join(tmpdir(), "frozen-lists-"));
    try {
      const write = (path: string, text: string) => {
        mkdirSync(dirname(join(repo, path)), { recursive: true });
        writeFileSync(join(repo, path), text);
      };
      const list = "dashboard/src/design/card-recipe-names.json";
      git(repo, "init", "-q", "-b", "main");
      write(list, names("a", "b"));
      git(repo, "add", list);
      git(repo, "commit", "-qm", "base");
      git(repo, "update-ref", "refs/remotes/origin/main", "HEAD");
      // Main moves on and drops "b"; the branch, cut earlier, adds "c".
      git(repo, "checkout", "-qb", "branch");
      git(repo, "checkout", "-q", "main");
      write(list, names("a"));
      git(repo, "commit", "-qam", "main shrinks");
      git(repo, "update-ref", "refs/remotes/origin/main", "HEAD");
      git(repo, "checkout", "-q", "branch");
      write(list, names("a", "b", "c"));

      const base = findBase(repo);
      expect(base).not.toBeNull();
      const was = showAt(base!, list);
      expect(was).toBe(names("a", "b"));
      expect(grewSince("names", was!, readFileSync(join(repo, list), "utf8"))).toEqual(["c (new)"]);
      expect(showAt(base!, "dashboard/src/design/missing.json")).toBeNull();
    } finally {
      rmSync(repo, { recursive: true, force: true });
    }
  }, 30_000);

  it("has no base outside a repository", () => {
    const dir = mkdtempSync(join(tmpdir(), "frozen-lists-none-"));
    try {
      expect(findBase(dir)).toBeNull();
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});

const BASE = findBase(SRC);

describe("every frozen list only shrinks", () => {
  it.skipIf(!BASE && !process.env.CI)("has history to compare with", () => {
    expect(BASE, "no merge base with origin/main: the CI checkout needs fetch-depth: 0").not.toBeNull();
  });

  it.skipIf(!BASE)("lists nothing that grew since the merge base with origin/main", () => {
    const grew = FROZEN.flatMap(({ path, kind }) => {
      const was = showAt(BASE!, path);
      if (was === null) return [];
      const now = readFileSync(join(BASE!.root, path), "utf8");
      return grewSince(kind, was, now).map((line) => `${path}: ${line}`);
    });
    expect(
      grew,
      "These frozen entries grew. A frozen list only shrinks: fix the copy that needs the room, " +
        "do not raise the list.",
    ).toEqual([]);
  });

  it("freezes lists that exist", () => {
    for (const { path } of FROZEN) {
      expect(() => readFileSync(join(SRC, "..", "..", path), "utf8"), path).not.toThrow();
    }
  });
});
