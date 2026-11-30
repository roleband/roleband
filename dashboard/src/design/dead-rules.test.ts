import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import type { CompPartSource, JobCompPackage } from "../api";

/* The dead-rules gate.
 *
 * A screen rebuild deletes components and leaves their CSS. Dead rules are
 * invisible precisely because they look deliberate, so a one-time sweep
 * re-rots on the next rebuild: a class selector is only as good as the test
 * that something still renders it.
 *
 * For every class selector in a stylesheet under src/, some non-test source
 * file must name the class whole: not as part of a longer name (`app-panel`
 * inside `app-panel-title`) or of a path (`cloud-models` inside
 * `/api/intelligence/cloud-models`). Composed names, `ui-badge-${tone}` or
 * `is-${tone}`, are the one hard part: the gate
 * carries a FROZEN prefix allowlist, and adding a row is a claim that a
 * component composes that family by interpolation (the composing file is
 * named beside each row; rows whose composer dies must go with it). The
 * tradeoff is explicit: a dead `.is-*` variant hides behind its family row,
 * so keep the families narrow.
 */

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..");

/* Derived from disk, not enumerated, so a new sheet is gated by default: a
 * hand-written list misses exactly the new sheets, which is the wrong
 * direction for a gate to fail in.
 *
 * EXEMPT is the escape hatch, and it is meant to stay near-empty: a sheet here
 * is one nothing checks. */
const EXEMPT: Record<string, string> = {};

function stylesheets(dir: string, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) stylesheets(path, acc);
    else if (name.endsWith(".css")) acc.push(relative(SRC, path));
  }
  return acc;
}

const SHEETS = stylesheets(SRC)
  .filter((sheet) => !(sheet in EXEMPT))
  .sort();

/** Frozen: families built by interpolation, each with its composing file. */
const COMPOSED_PREFIXES: Record<string, string> = {
  "ui-badge-": "ui/Badge.tsx (`ui-badge-${tone} ui-badge-${variant} ui-badge-${size}`)",
  // Primitives that compose their modifier from a prop.
  "ui-btn-": "ui/Button.tsx (`ui-btn-${variant}` + `ui-btn-${size}`)",
  "ui-sheet-": "ui/Sheet.tsx (`ui-sheet-${side}`)",
  "ui-search-": "ui/SearchField.tsx (`ui-search-${size}`)",
  "is-": "ui/Card.tsx (`is-${tone}`), features/intelligence/IntelligenceSection.tsx (`is-${origin}`)",
  "assessment-": "features/review/DecisionConsole.tsx (`assessment-${answer.recommendation}`)",
  "row-": "features/review/ComparisonLedger.tsx (`row-${row.key}`)",
  "pkg-": "features/job-detail/JobCompPanel.tsx (`pkg-${c.kind}`)",
  "req-band-": "features/job-detail/JobRequirementsPanel.tsx (`req-band-${skill.importance_band}`)",
  "jd-section-": "features/job-detail/JobDescription.tsx (`jd-section-${section.key}`)",
  "role-duplicate": "features/job-detail/LineageStack.tsx (`role-${mem.role}`)",
  "co-change-": "patterns/companies/CompanyChip.tsx (`co-change-${dir}`)",
  "split-src-": "features/job-detail/JobCompPanel.tsx (`split-src-${pkg.split_source}`)",
  "fresh-": "features/company-profiles/CompanyProfilePanel.tsx (`fresh-${freshness}`)",
  "health-": "features/company-profiles/CompanyProfilesView.tsx (`health-${c.data_health}`)",
};

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path, out);
    else if (/\.(tsx?|html)$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      out.push(path);
    }
  }
  return out;
}

/** The source with its comments blanked: a class named only in a comment is
 *  not rendered by anything. TypeScript and TSX go through the parser, so a
 *  `//` inside a string or JSX text is left alone; HTML loses its `<!-- -->`. */
function withoutComments(file: string, text: string): string {
  if (file.endsWith(".html")) return text.replace(/<!--[\s\S]*?-->/g, " ");
  const kind = file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, kind);
  const ranges = new Map<number, number>();
  const visit = (node: ts.Node) => {
    // `{/* ... */}` holds nothing but comments.
    if (ts.isJsxExpression(node) && !node.expression) ranges.set(node.getStart(sf), node.end);
    if (node.kind !== ts.SyntaxKind.JsxText) {
      for (const r of ts.getLeadingCommentRanges(text, node.pos) ?? []) ranges.set(r.pos, r.end);
    }
    for (const child of node.getChildren(sf)) visit(child);
  };
  visit(sf);
  let out = "";
  let at = 0;
  for (const [pos, end] of [...ranges].sort(([a], [b]) => a - b)) {
    out += `${text.slice(at, pos)} `;
    at = end;
  }
  return out + text.slice(at);
}

const referenceText = (files: readonly (readonly [file: string, text: string])[]) =>
  files.map(([file, text]) => withoutComments(file, text)).join("\n");

const referenceBlob = referenceText(
  [...walk(SRC), join(SRC, "..", "index.html")].map((f) => [f, readFileSync(f, "utf8")] as const),
);

function classesIn(css: string): Set<string> {
  const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const classes = new Set<string>();
  for (const [, selector] of stripped.matchAll(/([^{}]+)\{[^{}]*\}/g)) {
    for (const [, cls] of selector.matchAll(/\.([a-zA-Z][\w-]*)/g)) {
      classes.add(cls);
    }
  }
  return classes;
}

/* The characters that continue a name: a class name, a path segment or a
 * longer class it is the start or end of. A source mention with one of these
 * on either side is some other word that contains the class. */
const NAME_CHAR = "A-Za-z0-9/-";

function namedWhole(cls: string, source: string): boolean {
  const escaped = cls.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![${NAME_CHAR}])${escaped}(?![${NAME_CHAR}])`).test(source);
}

function deadClasses(css: string, source: string): string[] {
  return [...classesIn(css)]
    .filter((cls) => !namedWhole(cls, source))
    .filter((cls) => !Object.keys(COMPOSED_PREFIXES).some((p) => cls.startsWith(p)))
    .sort();
}

describe("dead rules", () => {
  it.each(SHEETS)("%s styles only classes something renders", (sheet) => {
    const css = readFileSync(join(SRC, sheet), "utf8");
    expect(
      deadClasses(css, referenceBlob),
      `${sheet} styles classes no component references. Delete the rules (a ` +
        `dead rule is invisible because it looks deliberate) or, if a component ` +
        `composes the name by interpolation, add its family to COMPOSED_PREFIXES ` +
        `with the composing file.`,
    ).toEqual([]);
  });

  it("counts a class as rendered only where the source names it whole", () => {
    const css = [
      ".cloud-models input, .cloud-models select { width: 100%; }",
      ".app-panel { padding: 0; }",
      ".app-panel-title { margin: 0; }",
      ".panel-title { margin: 0; }",
      ".card-head { gap: 0; }",
      ".lead { color: red; }",
    ].join("\n");
    const source = [
      `getJSON<CloudLLMState>("/api/intelligence/cloud-models");`,
      "postJSON(`/api/intelligence/cloud-models/${encodeURIComponent(id)}/test`);",
      `<h3 className="app-panel-title">{day}</h3>`,
      "<div className={`card-head ${open ? \"is-open\" : \"\"}`} />",
      `<p className="card lead" />`,
    ].join("\n");
    // A name met only inside a path, or at either end of a longer class, is
    // dead; one between quotes, a backtick or a space is rendered.
    expect(deadClasses(css, source)).toEqual(["app-panel", "cloud-models", "panel-title"]);
  });

  it("does not count a class named only in a comment as rendered", () => {
    const css = [".in-line { gap: 0; }", ".in-block { gap: 0; }", ".in-jsx { gap: 0; }", ".in-html { gap: 0; }", ".live { gap: 0; }", ".after-url { gap: 0; }"].join("\n");
    const tsx = [
      "// .in-line is gone",
      "/* the .in-block rule",
      "   was here */",
      `export const A = () => <div className="live">{/* .in-jsx */}</div>;`,
      `const url = "http://example.test"; const c = "after-url";`,
    ].join("\n");
    const html = `<!-- .in-html --><div id="root"></div>`;
    const reference = referenceText([["Probe.tsx", tsx], ["index.html", html]]);
    expect(deadClasses(css, reference)).toEqual(["in-block", "in-html", "in-jsx", "in-line"]);
  });

  it("paints every value a provenance chip is composed from", () => {
    // The other direction from the gate above: a composed class with NO rule.
    // A wire value without its rule renders unstyled, so it looks exactly like
    // a different value. Every wire value must have its rule.
    const surfaces = readFileSync(join(SRC, "design/surfaces.css"), "utf8");
    const values = [
      ...(["measured", "cross_family", "heuristic"] as const satisfies readonly NonNullable<JobCompPackage["split_source"]>[]),
      ...(["posted", "company_rule", "measured", "estimated", "mixed"] as const satisfies readonly CompPartSource[]),
    ];
    const unpainted = [...new Set(values)].filter(
      (value) => !new RegExp(`\\.split-src-${value}(?![\\w-])`).test(surfaces),
    );
    expect(unpainted, "split-src values with no rule in design/surfaces.css").toEqual([]);
  });

  it("lists no composed family whose composer is gone", () => {
    // The allowlist is frozen the same way DECOR_GLYPH_SELECTORS is: a row
    // whose composing interpolation is gone would quietly exempt a
    // whole family of future dead rules.
    const composers = [
      ["ui-badge-", "ui/Badge.tsx", /ui-badge-\$\{/],
      ["is-", "ui/Card.tsx", /is-\$\{/],
      ["assessment-", "features/review/DecisionConsole.tsx", /assessment-\$\{/],
      ["row-", "features/review/ComparisonLedger.tsx", /row-\$\{/],
      ["pkg-", "features/job-detail/JobCompPanel.tsx", /pkg-\$\{/],
      ["req-band-", "features/job-detail/JobRequirementsPanel.tsx", /req-band-\$\{/],
      ["jd-section-", "features/job-detail/JobDescription.tsx", /jd-section-\$\{/],
      ["role-duplicate", "features/job-detail/LineageStack.tsx", /role-\$\{/],
      ["co-change-", "patterns/companies/CompanyChip.tsx", /co-change-\$\{/],
      ["split-src-", "features/job-detail/JobCompPanel.tsx", /split-src-\$\{/],
      ["fresh-", "features/company-profiles/CompanyProfilePanel.tsx", /fresh-\$\{/],
      ["health-", "features/company-profiles/CompanyProfilesView.tsx", /health-\$\{/],
    ] as const;
    for (const [prefix, file, pattern] of composers) {
      expect(
        pattern.test(readFileSync(join(SRC, file), "utf8")),
        `COMPOSED_PREFIXES lists "${prefix}" but ${file} no longer composes it`,
      ).toBe(true);
    }
  });
});
