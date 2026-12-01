import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SRC, compareNames, inlineLabels, modules, recipeCopies, stylesheets, writesLabel, type Source } from "./recipes";

/* The small uppercase label is written by its owners.
 *
 * The label recipe is the whisper size, its weight and tracking, mono and
 * capitals; every copy of it sets its text in capitals, so that is what the
 * scan reads: `text-transform: uppercase`, small caps (`font-variant-caps`,
 * `font-variant`, the `font` shorthand), and an inline `textTransform` or
 * `fontVariant` style in a component. Its owners:
 *   - everything under `ui/`, the primitive tier;
 *   - `design/surfaces.css`: `.eyebrow`, the label itself, and `.data-table th`;
 *   - `patterns/figure-table.css`: the figure table's column heads;
 *   - `design/dataviz.css`: `.kpi-l`, the label of the shared KPI tile, in the
 *     sheet that states the data vocabulary once for every screen;
 *   - `design/materials/register-material.css`: the dialog form's own labels,
 *     a field's `label` and `.ledger-form-group-label` for a group of controls,
 *     one look for every dialog that wears the form.
 * `shell.css` is not an owner. Its two labels belong to the frame alone (the
 * rail brand's subtitle, on the rail's own palette, and the command palette's
 * section heads); no screen uses them, so they are inventory like any screen's.
 *
 * Every other rule that sets capitals is named in `label-recipe-names.json`
 * as `sheet :: selector`, and every inline style as `module ::
 * textTransform`, exact match both ways: a name that is not on the list fails,
 * and a listed name that no longer sets capitals fails until its line is
 * deleted. A second rule under a listed selector is a name of its own
 * (`sheet :: selector #2`), so a listed selector is not a place to add another
 * label. The list holds names, never a count, because a count lets a new copy
 * in whenever an old one leaves in the same change. Being on the list is an
 * inventory entry, not an endorsement.
 */

const LIST = "design/label-recipe-names.json";
const OWNERS = new Set([
  "design/surfaces.css",
  "patterns/figure-table.css",
  "design/dataviz.css",
  "design/materials/register-material.css",
]);
const owns = (rel: string) => rel.startsWith("ui/") || OWNERS.has(rel);

const labelCopies = (sheets: readonly Source[], scripts: readonly Source[] = []) =>
  new Map([...recipeCopies(sheets, owns, writesLabel), ...inlineLabels(scripts, owns)]);

describe("the uppercase label is written only by its owners", () => {
  const list: string[] = JSON.parse(readFileSync(join(SRC, LIST), "utf8"));
  const found = labelCopies(stylesheets(), modules());
  const { added, stale } = compareNames(list, found);

  it("keeps its list sorted and unique, so a diff reads as a diff", () => {
    expect(list).toEqual([...new Set(list)].sort());
  });

  it("finds no new uppercase label written outside its owners", () => {
    expect(
      added,
      `These write the small uppercase label outside ui/, surfaces.css, ` +
        `figure-table.css, dataviz.css and register-material.css ("#2" is a second rule ` +
        `under one selector):\n  ` +
        added.map((name) => `${name}  (${found.get(name)!.join(", ")})`).join("\n  ") +
        `\nPut the .eyebrow class on the element instead (docs/ui.md, "The ` +
        `primitive tier"). A role that needs another ink adds a rule that sets ` +
        `only its colour. Neither is a reason to add the rule to ${LIST}.`,
    ).toEqual([]);
  });

  it("drops a listed rule once it no longer sets uppercase", () => {
    expect(
      stale,
      `These entries in ${LIST} no longer match a rule that sets uppercase. ` +
        `Delete them in this change, so the slot cannot be filled again without ` +
        `notice:\n  ${stale.join("\n  ")}`,
    ).toEqual([]);
  });
});

describe("the label scan can see a label", () => {
  const label =
    "{ color: var(--app-text-faint); font-family: var(--app-font-mono); " +
    "font-size: var(--app-type-whisper); text-transform: uppercase; }";

  it("reports a label written in a screen sheet and in shell.css", () => {
    const found = labelCopies([
      ["features/probe/probe.css", `.probe-kicker ${label}`],
      ["shell.css", `.probe-rail-label ${label}`],
    ]);
    expect([...found.keys()]).toEqual([
      "features/probe/probe.css :: .probe-kicker",
      "shell.css :: .probe-rail-label",
    ]);
  });

  it("reports uppercase written with !important as well as without", () => {
    const important = ".probe-loud { font-size: var(--app-type-whisper); text-transform: uppercase !important; }";
    const plain = ".probe-quiet { text-transform: uppercase; }";
    expect([...labelCopies([["features/probe/probe.css", `${important} ${plain}`]]).keys()]).toEqual([
      "features/probe/probe.css :: .probe-loud",
      "features/probe/probe.css :: .probe-quiet",
    ]);
    expect(labelCopies([["features/probe/probe.css", ".probe-case { text-transform: capitalize !important; }"]]).size).toBe(0);
  });

  it("reports a second label under a selector that already has one", () => {
    const listed = `.probe-kicker ${label}`;
    const found = labelCopies([["features/probe/probe.css", `${listed} .probe-row { gap: 0; } ${listed}`]]);
    expect([...found.keys()]).toEqual([
      "features/probe/probe.css :: .probe-kicker",
      "features/probe/probe.css :: .probe-kicker #2",
    ]);
    expect(found.get("features/probe/probe.css :: .probe-kicker #2")).toEqual(["features/probe/probe.css:1"]);
  });

  it.each([
    "font-variant-caps: all-small-caps;",
    "font-variant-caps: small-caps !important;",
    "font-variant: all-petite-caps tabular-nums;",
    "font: small-caps 500 10px/1 var(--app-font-mono);",
  ])("reports a label set in small caps: %s", (caps) => {
    const found = labelCopies([["features/probe/probe.css", `.probe-caps { color: var(--app-text-faint); ${caps} }`]]);
    expect([...found.keys()]).toEqual(["features/probe/probe.css :: .probe-caps"]);
  });

  it("leaves other variants of a face alone", () => {
    const plain = ".probe-num { font-variant-numeric: tabular-nums; font-variant-caps: normal; font: 500 12px/1 var(--app-font-mono); }";
    expect(labelCopies([["features/probe/probe.css", plain]]).size).toBe(0);
  });

  it("reports a label written as an inline style, each one under its own name", () => {
    const module = `
      const head = { textTransform: "uppercase" as const, fontSize: 10 };
      export const Probe = ({ tone }: { tone: string }) => (
        <div>
          <span style={{ letterSpacing: 1, textTransform: tone }}>A</span>
          <span style={{ fontVariantCaps: "all-small-caps" }}>B</span>
          <span style={{ textTransform: "capitalize" }}>C</span>
          <span style={{ fontVariant: "tabular-nums" }}>D</span>
        </div>
      );`;
    const found = labelCopies([], [["features/probe/Probe.tsx", module]]);
    expect([...found.keys()]).toEqual([
      "features/probe/Probe.tsx :: textTransform",
      "features/probe/Probe.tsx :: textTransform #2",
      "features/probe/Probe.tsx :: fontVariantCaps",
    ]);
    expect(found.get("features/probe/Probe.tsx :: textTransform #2")).toEqual(["features/probe/Probe.tsx:5"]);
    expect(labelCopies([], [["ui/Probe.tsx", module]]).size).toBe(0);
  });

  it("leaves the owners alone, and a rule that only sets the ink", () => {
    for (const owner of [
      "ui/Probe.css",
      "design/surfaces.css",
      "patterns/figure-table.css",
      "design/dataviz.css",
      "design/materials/register-material.css",
    ]) {
      expect(labelCopies([[owner, `.probe-kicker ${label}`]]).size, owner).toBe(0);
    }
    const ink = ".probe-kicker.eyebrow { color: var(--app-text-muted); }";
    expect(labelCopies([["features/probe/probe.css", ink]]).size).toBe(0);
  });

  it("reads a label however it is spelled", () => {
    const spelled = (decl: string) =>
      [...recipeCopies([["features/probe/probe.css", `.probe-loud { ${decl} }`]], () => false, writesLabel).keys()];
    const FOUND = ["features/probe/probe.css :: .probe-loud"];
    expect(spelled("Text-Transform : UPPERCASE;")).toEqual(FOUND);
    expect(spelled("FONT-VARIANT-CAPS: Small-Caps;")).toEqual(FOUND);
    expect(spelled("text-transform: none;")).toEqual([]);
  });
});
