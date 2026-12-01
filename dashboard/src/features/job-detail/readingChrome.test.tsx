import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../../test/reducedMotion";
import { useReadingChrome } from "./readingChrome";

/* The pay panel's small copy grows in the side column as the panel leaves the
 * top of the scroll box, in step with the scroll; for a person who asked for
 * reduced motion it is either all there or not there. */

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

const rect = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 0, width: 0, height: bottom - top }) as DOMRect;

/** A posting scrolled until its pay panel has `panelBottom` left below the top
 *  of the scroll box, and the side column's dock for the copy that grows. */
function scrolledPosting(panelBottom: number) {
  const scroller = document.body.appendChild(document.createElement("div"));
  const title = scroller.appendChild(document.createElement("h1"));
  const main = scroller.appendChild(document.createElement("div"));
  const panel = main.appendChild(document.createElement("div"));
  panel.className = "pkg-panel";
  const dock = document.body.appendChild(document.createElement("div"));
  // jsdom has no layout: the box starts at 0 and the dock is on screen.
  scroller.getBoundingClientRect = () => rect(0, 600);
  panel.getBoundingClientRect = () => rect(panelBottom - 300, panelBottom);
  Object.defineProperty(dock, "offsetParent", { value: document.body });
  const { unmount } = renderHook(() =>
    useReadingChrome({ current: scroller }, { title, main, dock, role: null }),
  );
  return { dock, unmount };
}

describe("useReadingChrome", () => {
  it("grows the copy in step with the scroll", () => {
    setReducedMotion(false);
    // Halfway through its 170 px handover.
    const { dock, unmount } = scrolledPosting(85);
    expect(dock.style.getPropertyValue("--jd-dock")).toBe("0.5000");
    unmount();
  });

  it("holds the copy away until the panel has gone, for a person who asked for reduced motion", () => {
    setReducedMotion(true);
    const { dock, unmount } = scrolledPosting(85);
    expect(dock.style.getPropertyValue("--jd-dock")).toBe("0.0000");
    unmount();
  });

  it("shows it whole once the panel has gone, with or without reduced motion", () => {
    setReducedMotion(true);
    const { dock, unmount } = scrolledPosting(-50);
    expect(dock.style.getPropertyValue("--jd-dock")).toBe("1.0000");
    unmount();
  });
});
