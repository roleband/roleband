import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Abbr, LEAVE_GRACE_MS } from "./Abbr";

const isOpen = (tip: Element) => tip.hasAttribute("data-open");
const tipOf = (abbr: Element) => abbr.querySelector(".ui-abbr-tip")!;

afterEach(() => vi.useRealTimers());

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
    expect(tipOf(abbr)).toHaveTextContent(/^Total compensation$/);
    expect(tipOf(abbr)).toHaveAttribute("aria-hidden", "true");
    expect(isOpen(tipOf(abbr))).toBe(false);
  });

  it("opens on hover, and stays open while the pointer crosses onto the tip", () => {
    vi.useFakeTimers();
    render(<Abbr short="Est. TC" full="Estimated total compensation" />);
    const abbr = document.querySelector("abbr")!;
    const tip = tipOf(abbr);

    fireEvent.pointerEnter(abbr);
    expect(isOpen(tip)).toBe(true);
    // Off the short form, through the gap, onto the tip: still open.
    fireEvent.pointerLeave(abbr);
    act(() => { vi.advanceTimersByTime(LEAVE_GRACE_MS - 1); });
    expect(isOpen(tip)).toBe(true);
    fireEvent.pointerEnter(abbr);
    act(() => { vi.advanceTimersByTime(LEAVE_GRACE_MS); });
    expect(isOpen(tip), "the tip holds itself open").toBe(true);

    // Away for good: it closes once the grace has run.
    fireEvent.pointerLeave(abbr);
    act(() => { vi.advanceTimersByTime(LEAVE_GRACE_MS); });
    expect(isOpen(tip)).toBe(false);
  });

  it("hides on Escape without the pointer moving, and shows again on the next entry", () => {
    vi.useFakeTimers();
    render(<Abbr short="Est. TC" full="Estimated total compensation" />);
    const abbr = document.querySelector("abbr")!;
    const tip = tipOf(abbr);

    fireEvent.pointerEnter(abbr);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(isOpen(tip)).toBe(false);
    // Crossing within the grace is not a new entry: it stays hidden.
    fireEvent.pointerLeave(abbr);
    fireEvent.pointerEnter(abbr);
    expect(isOpen(tip)).toBe(false);

    fireEvent.pointerLeave(abbr);
    act(() => { vi.advanceTimersByTime(LEAVE_GRACE_MS); });
    fireEvent.pointerEnter(abbr);
    expect(isOpen(tip)).toBe(true);
  });

  it("holds Escape only while open, so a press with the tip closed reaches the surface beneath", () => {
    render(<Abbr short="Est. TC" full="Estimated total compensation" />);
    const press = new KeyboardEvent("keydown", { key: "Escape", cancelable: true });
    window.dispatchEvent(press);
    expect(press.defaultPrevented).toBe(false);
  });

  it("takes selection from where it sits rather than claiming it, so a control's label stays unselectable", () => {
    render(<p><Abbr short="Est. TC" full="Estimated total compensation" /></p>);
    const shown = screen.getByText("Est. TC");
    expect(shown).toHaveAttribute("aria-hidden", "true");
    expect(shown).toHaveClass("ui-abbr-short");
    // No region claim on the short form: a claim beats a control's own none
    // and the selection gate (tests/ux/selection.spec.ts) fails on it.
    expect(shown).not.toHaveAttribute("data-selection");
  });
});
