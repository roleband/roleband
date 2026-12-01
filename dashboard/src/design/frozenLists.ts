import { execFileSync } from "node:child_process";

/* The frozen lists and baselines the UI gates keep, and the comparison that
 * says one only shrank. Each gate holds its list to the tree it runs on; this
 * holds every list to the version on the merge base, so a number or a name
 * cannot be raised in the same change that needs the room. */

export type Kind =
  /** A JSON array of names. */
  | "names"
  /** A JSON object of numbers, nested to any depth: a counter per key. */
  | "counts"
  /** The rows of `LEGACY_EDGES` in `eslint.config.js`. */
  | "edges";

export type Frozen = { path: string; kind: Kind };

/** Paths from the repository root. */
export const FROZEN: readonly Frozen[] = [
  { path: "dashboard/src/design/card-recipe-names.json", kind: "names" },
  { path: "dashboard/src/design/label-recipe-names.json", kind: "names" },
  { path: "dashboard/src/design/button-paint-names.json", kind: "names" },
  { path: "dashboard/src/design/shared-classes-unnamed.json", kind: "names" },
  { path: "dashboard/src/design/rhythm-literals-baseline.json", kind: "counts" },
  { path: "dashboard/src/test/ratchet-baseline.json", kind: "counts" },
  { path: "dashboard/src/test/copy-check-baseline.json", kind: "counts" },
  { path: "dashboard/eslint.config.js", kind: "edges" },
];

/** What a list holds, as a map from entry to size: a name is 1, a counter is
 *  its number. */
function entries(kind: Kind, text: string): Map<string, number> {
  const out = new Map<string, number>();
  if (kind === "names") {
    for (const name of JSON.parse(text) as string[]) out.set(name, 1);
  } else if (kind === "counts") {
    const walk = (value: unknown, path: string[]) => {
      if (typeof value === "number") out.set(path.join(" > "), value);
      else if (Array.isArray(value)) value.forEach((item) => out.set([...path, JSON.stringify(item)].join(" > "), 1));
      else if (value && typeof value === "object") {
        for (const [key, inner] of Object.entries(value)) walk(inner, [...path, key]);
      }
    };
    walk(JSON.parse(text), []);
  } else {
    const start = text.indexOf("export const LEGACY_EDGES");
    if (start < 0) return out;
    const open = text.indexOf("[", start);
    let depth = 0;
    let end = open;
    for (; end < text.length; end++) {
      if (text[end] === "[") depth++;
      else if (text[end] === "]" && --depth === 0) break;
    }
    const body = text.slice(open, end + 1);
    for (const row of body.matchAll(/file:\s*(['"`])(.*?)\1[\s\S]*?imports:\s*(['"`])(.*?)\3/g)) {
      out.set(`${row[2]} imports ${row[4]}`, 1);
    }
  }
  return out;
}

/** What an entry keeps when it only moved, or null when it cannot move. A
 *  `file :: selector` name keeps its selector; a counter keeps its key below
 *  the first level, so a sheet or folder may be renamed but a counter of one
 *  habit never pays for another. Matching the whole remainder, not a total, is
 *  what keeps a fixed entry from making room for an unrelated new one. */
function movedAs(kind: Kind, name: string): string | null {
  if (kind === "edges") return null;
  if (kind === "names") {
    const at = name.indexOf(" :: ");
    return at < 0 ? null : name.slice(at);
  }
  return name.split(" > ").slice(1).join(" > ");
}

/** What `head` holds that `base` did not. A counter that was already there and
 *  went up is growth. A new entry is not, when the change took out an entry it
 *  only moved from (see `movedAs`) of at least its size; each entry taken out
 *  pays for one. Returns the lines that say what grew, none when nothing did. */
export function grewSince(kind: Kind, base: string, head: string): string[] {
  const before = entries(kind, base);
  const after = entries(kind, head);
  const grew: string[] = [];
  for (const [name, size] of after) {
    const was = before.get(name);
    if (was !== undefined && size > was) grew.push(`${name}: ${was} -> ${size}`);
  }
  const added = [...after].filter(([name, size]) => !before.has(name) && size > 0).sort(([a], [b]) => (a < b ? -1 : 1));
  const removed = [...before].filter(([name]) => !after.has(name));
  const spent = new Set<string>();
  for (const [name, size] of added) {
    const key = movedAs(kind, name);
    const from = key === null ? undefined : removed.find(
      ([old, oldSize]) => !spent.has(old) && oldSize >= size && movedAs(kind, old) === key,
    );
    if (from) {
      spent.add(from[0]);
      continue;
    }
    const entry = kind === "counts" ? `${name}: ${size}` : name;
    grew.push(`${entry} (new)`);
  }
  return grew;
}

const git = (cwd: string, ...args: string[]) =>
  execFileSync("git", args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], maxBuffer: 64 * 1024 * 1024 });

export type Base = { root: string; commit: string };

/** The repository root and the commit this branch left `origin/main` at, or
 *  null when the checkout has no history to read. */
export function findBase(from: string, ref = "origin/main"): Base | null {
  try {
    const root = git(from, "rev-parse", "--show-toplevel").trim();
    return { root, commit: git(root, "merge-base", "HEAD", ref).trim() };
  } catch {
    return null;
  }
}

/** A file as it was at the base commit, or null when it did not exist there. */
export function showAt(base: Base, path: string): string | null {
  try {
    return git(base.root, "show", `${base.commit}:${path}`);
  } catch {
    return null;
  }
}
