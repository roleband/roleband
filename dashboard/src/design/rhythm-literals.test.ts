import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SRC, stylesheets } from "./recipes";
import { literalsIn } from "./rhythm";

/* RHYTHM LITERALS ONLY FALL.
 *
 * `geometry.test.ts` holds the sheets it enrols at no rhythm literal (a bare
 * length from 4px to 48px in padding, margin, gap or radius, in px, rem or em). Every other sheet keeps
 * a count in `rhythm-literals-baseline.json` that may only fall: a sheet over
 * its number fails, and a sheet under it fails until the number is lowered, so
 * the slack never lets a new literal in. A sheet not in the file is held at
 * none. Distance comes from `--app-space-*`, a corner from `--app-radius-*`.
 */

const BASELINE_FILE = "design/rhythm-literals-baseline.json";
const BASELINE: Record<string, number> = JSON.parse(readFileSync(join(SRC, BASELINE_FILE), "utf8"));

const COUNTS: Record<string, number> = Object.fromEntries(
  stylesheets()
    .map(([rel, text]) => [rel, literalsIn(text).length] as const)
    .filter(([, n]) => n > 0),
);

describe("rhythm literals only fall", () => {
  it("keeps its baseline sorted, so a diff reads as a diff", () => {
    const keys = Object.keys(BASELINE);
    expect(keys).toEqual([...keys].sort());
  });

  it("no sheet sets more rhythm literals than its frozen number", () => {
    const over = Object.entries(COUNTS)
      .filter(([file, n]) => n > (BASELINE[file] ?? 0))
      .map(([file, n]) =>
        `${file}: ${n} (frozen at ${BASELINE[file] ?? 0}). Space with --app-space-1..6, ` +
        `round with --app-radius-sm..xl, size a control with --app-control-*:\n    ` +
        literalsIn(readFileSync(join(SRC, file), "utf8")).join("\n    "));
    expect(over, over.join("\n")).toEqual([]);
  });

  it("a sheet below its number has its number lowered", () => {
    const slack = Object.entries(BASELINE)
      .filter(([file, n]) => (COUNTS[file] ?? 0) < n)
      .map(([file, n]) => `${file}: ${COUNTS[file] ?? 0} (frozen at ${n}; lower it in ${BASELINE_FILE})`);
    expect(slack, slack.join("\n")).toEqual([]);
  });

  it("counts what it claims to: rhythm px in the band, never a token or another property", () => {
    expect(literalsIn(".a { padding: 6px 10px; gap: 12px; border-radius: 8px; }")).toHaveLength(4);
    expect(literalsIn(".b { margin: 0 auto 2px; padding: 1px 3px; gap: 64px; }")).toHaveLength(0);
    expect(literalsIn(".c { padding: var(--app-space-2); width: 24px; height: 12px; }")).toHaveLength(0);
    expect(literalsIn(".d { /* padding: 12px */ margin: calc(var(--app-space-2) - 2px); }")).toHaveLength(0);
  });

  it.each([
    "padding-inline-start", "padding-inline-end", "padding-block-start", "padding-block-end",
    "margin-inline-start", "margin-inline-end", "margin-block-start", "margin-block-end",
    "border-top-left-radius", "border-top-right-radius",
    "border-bottom-right-radius", "border-bottom-left-radius",
  ])("reads %s, and a token there is none", (prop) => {
    expect(literalsIn(`.e { ${prop}: 12px; }`)).toEqual([`${prop}: 12px`]);
    expect(literalsIn(`.e { ${prop}: var(--app-space-2); }`)).toEqual([]);
  });

  it("leaves dimensions and look-alike properties out", () => {
    expect(literalsIn(
      ".f { width: 12px; min-width: 24px; border-top-width: 6px; inset-inline-start: 12px; " +
        "scroll-padding-inline-start: 12px; scroll-margin-top: 12px; }",
    )).toEqual([]);
  });

  it("reads rem and em as the px they stand for, in the same band", () => {
    expect(literalsIn(".h { padding: 0.75rem 1.5em; gap: .5rem; }")).toEqual([
      "padding: 0.75rem 1.5em", "padding: 0.75rem 1.5em", "gap: .5rem",
    ]);
    expect(literalsIn(".h { margin: 0.125rem 0.1em; padding: 4rem; gap: 0; }")).toEqual([]);
    expect(literalsIn(".h { padding: var(--app-space-2) 1rem; }")).toEqual(["padding: var(--app-space-2) 1rem"]);
    expect(literalsIn(".h { margin: calc(var(--app-space-2) - 0.5em); gap: var(--probe-gap, 1rem); }")).toEqual([]);
    expect(literalsIn(".h { margin: -0.5rem -6px 0 0; }")).toHaveLength(2);
  });

  it("reads a calc() of literal lengths alone as those lengths", () => {
    expect(literalsIn(".i { padding: calc(12px); }")).toEqual(["padding: calc(12px)"]);
    expect(literalsIn(".i { gap: calc(6px + 0.5rem); }")).toHaveLength(2);
    expect(literalsIn(".i { gap: calc(100% - 12px) calc(1em + 1vw); }")).toEqual([]);
    expect(literalsIn(".i { margin: calc(2px * 1); }")).toEqual([]);
  });

  it("counts a literal beside a token, never a px inside a function", () => {
    expect(literalsIn(".g { padding: var(--app-space-2) 12px; }")).toEqual(["padding: var(--app-space-2) 12px"]);
    expect(literalsIn(".g { padding: var(--app-space-2) var(--app-space-3); }")).toEqual([]);
    expect(literalsIn(".g { padding: calc((var(--app-control-sm) - 12px) / 2) 10px; }")).toHaveLength(1);
    expect(literalsIn(".g { gap: clamp(8px, 2vw, 24px) 12px; }")).toHaveLength(1);
    expect(literalsIn(".g { padding: 6px max(6px, env(safe-area-inset-bottom, 8px)); }")).toHaveLength(2);
    expect(literalsIn(".g { margin: var(--app-space-2, 12px); }")).toEqual([]);
  });

  it("reads a literal however it is spelled: case, a space before the colon, a zero term in calc()", () => {
    expect(literalsIn(".j { padding: 13PX; }")).toEqual(["padding: 13PX"]);
    expect(literalsIn(".j { PADDING: 0.75REM; Gap: 12Px; }")).toHaveLength(2);
    expect(literalsIn(".j { padding : 13px; gap\t:\n12px; }")).toHaveLength(2);
    expect(literalsIn(".j { padding: calc(0% + 13px); }")).toHaveLength(1);
    expect(literalsIn(".j { padding: CALC(13PX); }")).toHaveLength(1);
    expect(literalsIn(".j { padding: calc(0px + 13px); }")).toHaveLength(1);
    // A percentage that is not zero still takes the length off a measure.
    expect(literalsIn(".j { padding: calc(100% - 13px); }")).toEqual([]);
    expect(literalsIn(".j { padding: VAR(--app-space-2, 13PX); }")).toEqual([]);
    expect(literalsIn(".j { padding: 13PX; /* PADDING: 13PX */ }")).toHaveLength(1);
  });
});
