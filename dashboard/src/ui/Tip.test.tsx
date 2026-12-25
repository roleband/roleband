import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Tip } from "./Tip";

function Marked({ onDismiss, roomy }: { onDismiss: () => void; roomy?: boolean }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  return (
    <button ref={setAnchor} type="button">
      Mark
      {anchor && <Tip anchor={anchor} roomy={roomy} onDismiss={onDismiss}>Applied 37 days ago</Tip>}
    </button>
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Tip", () => {
  it("stands beside its anchor, says nothing to a screen reader and takes no name from it", () => {
    render(<Marked onDismiss={vi.fn()} />);
    const mark = screen.getByRole("button");
    vi.spyOn(mark, "getBoundingClientRect").mockReturnValue(new DOMRect(40, 100, 60, 20));
    fireEvent(window, new Event("resize"));

    const tip = screen.getByText("Applied 37 days ago");
    expect(tip.style.left).toBe("40px");
    expect(parseFloat(tip.style.top), "under the anchor").toBeGreaterThanOrEqual(120);
    expect(mark).toHaveAccessibleName("Mark");
  });

  it("is placed again when it grows while open, so it never runs off the window's foot", () => {
    const resized = new Map<Element, () => void>();
    const stop = vi.fn();
    vi.stubGlobal("ResizeObserver", class {
      constructor(private run: () => void) {}
      observe(element: Element) { resized.set(element, this.run); }
      disconnect() { stop(); }
    });
    let height = 40;
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(() => height);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(40, window.innerHeight - 100, 60, 20));
    const { unmount } = render(<Marked onDismiss={vi.fn()} />);
    const tip = screen.getByText("Applied 37 days ago");
    expect(tip.dataset.side).toBe("below");

    height = 300;
    resized.get(tip)!();
    expect(tip.dataset.side).toBe("above");
    expect(parseFloat(tip.style.top) + height).toBeLessThanOrEqual(window.innerHeight - 100);
    unmount();
    expect(stop).toHaveBeenCalled();
  });

  it("takes a panel's inset only for a list", () => {
    // Tip.css gives the inset to `data-roomy`.
    const { rerender } = render(<Marked onDismiss={vi.fn()} roomy />);
    const tip = screen.getByText("Applied 37 days ago");
    expect(tip).toHaveAttribute("data-roomy");
    rerender(<Marked onDismiss={vi.fn()} />);
    expect(tip).not.toHaveAttribute("data-roomy");
  });

  it("asks to be put away on Escape, and takes that press for itself", () => {
    const onDismiss = vi.fn();
    render(<Marked onDismiss={onDismiss} />);
    const press = new KeyboardEvent("keydown", { key: "Escape", cancelable: true });
    window.dispatchEvent(press);
    expect(onDismiss).toHaveBeenCalledOnce();
    expect(press.defaultPrevented).toBe(true);
  });
});
