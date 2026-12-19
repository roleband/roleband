import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { StageSlug } from "../../copy/vocabulary";
import { msg } from "../../test/msg";
import { MenuItem } from "../../ui";
import { StageMenu } from "./StageMenu";

/* The stage menu's shape, the same wherever it opens: the captures where
 * offered, the five stages, the endings together, then a way out. No group
 * draws a heading, yet each named group keeps its name for a screen reader;
 * every name starts on one edge, and a key follows its name. */

const LABEL = "Move Staff Engineer";

function Harness({ current, endedAt = null, capture = false, out = false, onMove = vi.fn() }: {
  current: StageSlug;
  endedAt?: StageSlug | null;
  capture?: boolean;
  out?: boolean;
  onMove?: (stage: StageSlug) => void;
}) {
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  return (
    <>
      <button ref={setAnchor}>Open</button>
      <StageMenu
        current={current}
        endedAt={endedAt}
        label={LABEL}
        anchor={anchor}
        isOpen={anchor != null}
        onClose={() => undefined}
        onMove={onMove}
        onCapture={capture ? () => undefined : undefined}
      >
        {out && <MenuItem onSelect={() => undefined}>{msg("applications-menu-remove")}</MenuItem>}
      </StageMenu>
    </>
  );
}

const STAGES = ["saved", "researching", "applied", "interviewing", "offer"] as const;
const NAMES: Partial<Record<StageSlug, () => string>> = {
  saved: () => msg("taxonomy-stage-saved"),
  researching: () => msg("taxonomy-stage-researching"),
  applied: () => msg("taxonomy-stage-applied"),
  interviewing: () => msg("taxonomy-stage-interviewing"),
  offer: () => msg("taxonomy-stage-offer"),
  withdrawn: () => msg("taxonomy-stage-withdrawn"),
  rejected: () => msg("taxonomy-stage-rejected"),
  role_closed: () => msg("taxonomy-stage-role-closed"),
};
const name = (stage: StageSlug) => NAMES[stage]!();

/** Each group's rows, by the words a person reads on them, in order. */
function groups(menu: HTMLElement): string[][] {
  return within(menu).getAllByRole("group").map((group) =>
    within(group).getAllByRole("button").map((row) => row.querySelector(".ui-menu-label")!.textContent ?? ""));
}

describe("the stage menu", () => {
  it("draws no heading over its groups, and a screen reader still hears the stages' and the endings' names", async () => {
    render(<Harness current="applied" capture out />);
    const menu = await screen.findByRole("dialog", { name: LABEL });
    expect(menu.querySelector(".ui-menu-heading"), "no heading is drawn").toBeNull();
    for (const heading of [
      msg("applications-menu-move-to"), msg("applications-menu-endings"),
      msg("applications-column-decided"), msg("applications-column-closed"),
    ]) expect(within(menu).queryByText(heading), heading).toBeNull();

    expect(groups(menu)).toEqual([
      [msg("applications-menu-add-step"), msg("applications-menu-add-comment")],
      STAGES.map(name),
      [name("withdrawn"), name("rejected"), name("role_closed")],
      [msg("applications-menu-remove")],
    ]);
    const stages = within(menu).getByRole("group", { name: msg("applications-menu-move-to") });
    expect(within(stages).getAllByRole("button").map((row) => row.textContent)).toEqual(STAGES.map((stage, at) => `${name(stage)}${at + 1}`));
    const endings = within(menu).getByRole("group", { name: msg("applications-menu-endings") });
    expect(within(endings).getAllByRole("button"), "the endings stand together, in one group").toHaveLength(3);
  });

  it("names each stage by its word alone, with no date, and its key in aria-keyshortcuts", async () => {
    render(<Harness current="applied" />);
    const menu = await screen.findByRole("dialog", { name: LABEL });
    for (const [at, stage] of STAGES.entries()) {
      const row = within(menu).getByRole("button", { name: name(stage) });
      expect(row).toHaveAttribute("aria-keyshortcuts", String(at + 1));
      expect(row.textContent, "the word and its key, and nothing else").toBe(`${name(stage)}${at + 1}`);
    }
    for (const stage of ["withdrawn", "rejected", "role_closed"] as const) {
      expect(within(menu).getByRole("button", { name: name(stage) }).textContent).toBe(name(stage));
    }
  });

  it("puts every key after its name, so the names start on one edge", async () => {
    render(<Harness current="saved" capture />);
    const menu = await screen.findByRole("dialog", { name: LABEL });
    expect(menu.querySelector(".ui-menu-lead"), "nothing leads a row").toBeNull();
    const keyed = [...menu.querySelectorAll<HTMLElement>(".ui-menu-item")].filter((row) => row.querySelector(".kbd"));
    expect(keyed.map((row) => row.querySelector(".kbd")!.textContent)).toEqual(["N", "C", "1", "2", "3", "4", "5"]);
    for (const row of keyed) {
      const parts = [...row.children].map((part) => part.className);
      expect(parts[0], row.textContent ?? "").toBe("ui-menu-label");
      expect(parts[1], "the key follows the name").toBe("ui-menu-detail");
      expect(row.querySelector(".ui-menu-detail > .kbd")).not.toBeNull();
    }
  });

  it("offers an ended role the other endings it can reach in the same one group, its own ticked", async () => {
    render(<Harness current="rejected" endedAt="interviewing" />);
    const menu = await screen.findByRole("dialog", { name: LABEL });
    const endings = within(menu).getByRole("group", { name: msg("applications-menu-endings") });
    const rows = within(endings).getAllByRole("button");
    expect(rows.map((row) => row.textContent)).toEqual([name("withdrawn"), name("rejected"), name("role_closed")]);
    expect(within(endings).getByRole("button", { name: name("rejected") })).toHaveAttribute("aria-current", "true");
  });

  it("offers only the endings that can happen: before applying, the role closing", async () => {
    render(<Harness current="saved" />);
    const menu = await screen.findByRole("dialog", { name: LABEL });
    expect(groups(menu)).toEqual([STAGES.map(name), [name("role_closed")]]);
  });

  it("moves on a row's press and on its number key", async () => {
    const onMove = vi.fn();
    render(<Harness current="saved" onMove={onMove} />);
    const menu = await screen.findByRole("dialog", { name: LABEL });
    await userEvent.click(within(menu).getByRole("button", { name: name("applied") }));
    expect(onMove).toHaveBeenLastCalledWith("applied");
    await userEvent.keyboard("4");
    expect(onMove).toHaveBeenLastCalledWith("interviewing");
  });
});
