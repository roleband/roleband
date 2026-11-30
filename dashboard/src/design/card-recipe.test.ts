import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SRC, compareNames, recipeCopies, stylesheets, writesCard, type Source } from "./recipes";

/* The card is written in three places.
 *
 * The card recipe is a 1px hairline, `--app-radius-lg` and a card inset
 * (`card-inset.test.ts` holds the inset's steps), in the shorthands or in their
 * longhands (`border-width`, the four corner radii, `padding-block` with
 * `padding-inline`). Three sheets own it: `ui/Card.css` (the `Card`
 * component), `design/overlays.css` (`.panel`, the card without `Card`'s
 * heading) and `design/settings.css` (the setup walk's card). A selector
 * anywhere else whose rules write all three, in one rule or over several in
 * the same sheet, is a card of its own.
 *
 * Every such selector is named in `card-recipe-names.json` as
 * `sheet :: selector`, exact match both ways: a name that is not on the list
 * fails, and a listed name that no longer writes the recipe fails until its
 * line is deleted, so a move onto `Card` or `.panel` banks its win. A second
 * rule that writes the whole recipe under a listed selector is a name of its
 * own (`sheet :: selector #2`). The list holds names, never a count, because a
 * count lets a new copy in whenever an old one leaves in the same change.
 * Being on the list is an inventory entry, not an endorsement.
 */

const LIST = "design/card-recipe-names.json";
const OWNERS = new Set(["ui/Card.css", "design/overlays.css", "design/settings.css"]);

const cardCopies = (sheets: readonly Source[]) => recipeCopies(sheets, (rel) => OWNERS.has(rel), writesCard);

describe("the card recipe is written only by its owners", () => {
  const list: string[] = JSON.parse(readFileSync(join(SRC, LIST), "utf8"));
  const found = cardCopies(stylesheets());
  const { added, stale } = compareNames(list, found);

  it("keeps its list sorted and unique, so a diff reads as a diff", () => {
    expect(list).toEqual([...new Set(list)].sort());
  });

  it("finds no new card written outside ui/Card.css, overlays.css and settings.css", () => {
    expect(
      added,
      `These rules write the card recipe (1px hairline, --app-radius-lg, a card ` +
        `inset) outside the sheets that own it ("#2" is a second rule under one ` +
        `selector):\n  ` +
        added.map((name) => `${name}  (${found.get(name)!.join(", ")})`).join("\n  ") +
        `\nUse ui/Card, or the .panel class for a card without Card's heading ` +
        `(docs/ui.md, "The primitive tier"). Neither is a reason to add the rule ` +
        `to ${LIST}.`,
    ).toEqual([]);
  });

  it("drops a listed rule once it no longer writes the recipe", () => {
    expect(
      stale,
      `These entries in ${LIST} no longer match a rule that writes the card ` +
        `recipe. Delete them in this change, so the slot cannot be filled again ` +
        `without notice:\n  ${stale.join("\n  ")}`,
    ).toEqual([]);
  });
});

describe("the card scan can see a card", () => {
  const card = ".x { padding: var(--app-space-5); border: 1px solid var(--app-border); border-radius: var(--app-radius-lg); }";

  it("reports a card written in a screen sheet, under its selector", () => {
    const found = cardCopies([["features/probe/probe.css", card.replace(".x", ".probe-box, .probe-tile")]]);
    expect([...found.keys()]).toEqual([
      "features/probe/probe.css :: .probe-box",
      "features/probe/probe.css :: .probe-tile",
    ]);
  });

  it("reports a card nested inside another rule or a media query", () => {
    const nested = `.probe-screen { display: grid; @media (min-width: 900px) { .probe-box ${card.slice(3)} } }`;
    expect([...cardCopies([["features/probe/probe.css", nested]]).keys()]).toEqual([
      "features/probe/probe.css :: .probe-screen .probe-box",
    ]);
  });

  const names = (css: string) => [...cardCopies([["features/probe/probe.css", css]]).keys()];
  const PROBE = ["features/probe/probe.css :: .x"];

  it("reports a card whose border is written in longhands", () => {
    const longhand = card.replace(
      "border: 1px solid var(--app-border);",
      "border-width: 1px; border-style: solid; border-color: var(--app-border);",
    );
    expect(names(longhand)).toEqual(PROBE);
    expect(names(longhand.replace("border-width: 1px;", "border-width: 0;"))).toEqual([]);
  });

  it.each([
    "padding-block: var(--app-space-5); padding-inline: var(--app-space-4);",
    "padding-top: var(--app-space-5); padding-bottom: 0; padding-inline-start: var(--app-space-5);",
    "padding-block-start: 16px; padding-left: 16px;",
  ])("reports a card whose inset is written by axis or by side: %s", (inset) => {
    expect(names(card.replace("padding: var(--app-space-5);", inset))).toEqual(PROBE);
  });

  it("needs an inset on both axes, at a card step", () => {
    const sides = (inset: string) => names(card.replace("padding: var(--app-space-5);", inset));
    expect(sides("padding-block: var(--app-space-5);")).toEqual([]);
    expect(sides("padding-block: var(--app-space-5); padding-inline: var(--app-space-2);")).toEqual([]);
    expect(sides("padding-block: var(--app-space-5); padding-inline: 0;")).toEqual([]);
  });

  it("reports a card whose corners are written one by one, all four", () => {
    const corners = (list: string[]) =>
      card.replace(
        "border-radius: var(--app-radius-lg);",
        list.map((corner) => `border-${corner}-radius: var(--app-radius-lg);`).join(" "),
      );
    expect(names(corners(["top-left", "top-right", "bottom-right", "bottom-left"]))).toEqual(PROBE);
    expect(names(corners(["start-start", "start-end", "end-end", "end-start"]))).toEqual(PROBE);
    expect(names(corners(["top-left", "top-right"]))).toEqual([]);
  });

  it("reports a card split over rules of one selector, with every line that writes it", () => {
    const split =
      ".x, .y { border: 1px solid var(--app-border); }\n" +
      ".other { padding: var(--app-space-5); }\n" +
      "@media (min-width: 900px) { .x { padding: var(--app-space-5); border-radius: var(--app-radius-lg); } }";
    const found = cardCopies([["features/probe/probe.css", split]]);
    expect([...found.keys()]).toEqual(PROBE);
    expect(found.get(PROBE[0])).toEqual(["features/probe/probe.css:1", "features/probe/probe.css:3"]);
  });

  it("reports a second card under a selector that already has one", () => {
    const found = cardCopies([["features/probe/probe.css", `${card}\n.x { padding: var(--app-space-4); }\n${card}`]]);
    expect([...found.keys()]).toEqual([PROBE[0], `${PROBE[0]} #2`]);
    expect(found.get(`${PROBE[0]} #2`)).toEqual(["features/probe/probe.css:3"]);
  });

  it("leaves the owners, a frame with no inset and a bar alone", () => {
    expect(cardCopies([["design/overlays.css", card]]).size).toBe(0);
    const frame = card.replace("var(--app-space-5)", "0");
    const bar = card.replace("var(--app-space-5)", "var(--app-space-2)");
    const tile = card.replace("var(--app-radius-lg)", "var(--app-radius-md)");
    expect(cardCopies([["features/probe/probe.css", `${frame} ${bar} ${tile}`]]).size).toBe(0);
  });

  it("reads a card however it is spelled: case in names and units, calc() around a literal", () => {
    expect(names(card.replace("1px solid", "1PX solid"))).toEqual(PROBE);
    expect(names(card.replace("padding:", "PADDING :").replace("border:", "Border :"))).toEqual(PROBE);
    expect(names(card.replace("var(--app-space-5)", "calc(0% + 16px)"))).toEqual(PROBE);
    expect(names(card.replace("var(--app-space-5)", "calc(0% + 8PX)"))).toEqual([]);
    expect(names(card.replace("var(--app-space-5)", "12PX"))).toEqual([]);
  });
});
