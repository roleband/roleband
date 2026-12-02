import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Abbr } from "./Abbr";

describe("Abbr", () => {
  it("shows the short form, carries the full words in its own tip, and speaks only the full words", () => {
    render(<table><thead><tr><th><Abbr short="TC" full="Total compensation" /></th></tr></thead></table>);
    const head = screen.getByRole("columnheader");
    expect(head).toHaveAccessibleName("Total compensation");
    expect(head).not.toHaveAccessibleName(/TC/);
    const abbr = head.querySelector("abbr")!;
    // The tip is the app's, not the browser's title tooltip, and a reader
    // does not hear the full words twice.
    expect(abbr).not.toHaveAttribute("title");
    const tip = abbr.querySelector(".ui-abbr-tip")!;
    expect(tip).toHaveTextContent(/^Total compensation$/);
    expect(tip).toHaveAttribute("aria-hidden", "true");
  });

  it("lets the short form on screen be selected, though readers skip it", () => {
    render(<p><Abbr short="Est. TC" full="Estimated total compensation" /></p>);
    const shown = screen.getByText("Est. TC");
    expect(shown).toHaveAttribute("aria-hidden", "true");
    // The shell makes aria-hidden text unselectable; this is the one claim
    // that takes it back (shell.css, data-selection).
    expect(shown).toHaveAttribute("data-selection", "content");
    // Neither copy of the full words joins it on the clipboard.
    expect(screen.getAllByText("Estimated total compensation").every((el) => !el.hasAttribute("data-selection"))).toBe(true);
  });
});
