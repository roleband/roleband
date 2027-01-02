import { render, screen } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { heldShift, laidOutEdge, useWholePixels, wholePixelShift } from "./wholePixels";

describe("wholePixelShift", () => {
  it("moves an edge to the nearest whole pixel, either way", () => {
    expect(wholePixelShift(147.234375, 1)).toBeCloseTo(-0.234375, 6);
    expect(wholePixelShift(256.734375, 1)).toBeCloseTo(0.265625, 6);
    expect(wholePixelShift(440.5, 1)).toBe(0.5);
  });

  it("leaves an edge that is already on one where it is", () => {
    expect(wholePixelShift(920, 1)).toBe(0);
    expect(wholePixelShift(919.9996, 1)).toBe(0);
    expect(Object.is(wholePixelShift(920.0004, 1), 0)).toBe(true);
  });

  it("answers in 64ths, the step layout keeps: a measure a hair off still gives the whole step", () => {
    // 92 and 31/64, measured through a transform and so a hair under it. Cut
    // down instead of rounded, the shift would be 30/64 and leave the edge off.
    expect(wholePixelShift(92.484375 - 0.00002, 1)).toBe(-31 / 64);
    expect(wholePixelShift(92.484375 + 0.00002, 1)).toBe(-31 / 64);
  });

  it("answers in the element's own pixels: a magnified element moves less of them", () => {
    const shift = wholePixelShift(455.5, 1.15);
    expect(shift).toBe(Math.round((0.5 / 1.15) * 64) / 64);
    // As near the whole pixel as a 64th of the element's pixel reaches.
    expect(Math.abs(455.5 + shift * 1.15 - 456)).toBeLessThanOrEqual(1.15 / 128);
  });
});

describe("heldShift", () => {
  it("keeps the side it chose for an edge half a pixel from both, whichever way the next measure leans", () => {
    expect(wholePixelShift(440.5 - 0.00002, 1)).toBe(-0.5);
    expect(heldShift(440.5 - 0.00002, 0.5, 1)).toBe(0.5);
    expect(heldShift(440.5 + 0.00002, -0.5, 1)).toBe(-0.5);
  });

  it("keeps it for a magnified element, whose shift reaches the pixel only to a 64th of its own", () => {
    const first = wholePixelShift(543.5, 1.15);
    expect(heldShift(543.5 - 0.004, first, 1.15)).toBe(first);
  });

  it("asks anew once the edge has moved off the pixel, or has no shift yet", () => {
    expect(heldShift(120.75, 0.5, 1)).toBe(0.25);
    expect(heldShift(390, 0.5, 1)).toBe(0);
    expect(heldShift(440.5, 0, 1)).toBe(0.5);
  });
});

describe("laidOutEdge", () => {
  it("is the drawn edge when nothing moves the box", () => {
    expect(laidOutEdge(440.5, { origin: 360, scale: 1, move: 0, shift: 0, zoom: 1 })).toBe(440.5);
  });

  it("takes back a shift already applied, so a second measure asks for the same shift", () => {
    const first = wholePixelShift(laidOutEdge(440.5, { origin: 360, scale: 1, move: 0, shift: 0, zoom: 1 }), 1);
    const drawn = 440.5 + first;
    expect(drawn).toBe(441);
    const again = wholePixelShift(laidOutEdge(drawn, { origin: 360, scale: 1, move: 0, shift: first, zoom: 1 }), 1);
    expect(again).toBe(first);
  });

  it("takes back an entrance that draws the box smaller and lower than it stands", () => {
    // A box 720 by 816 laid out at (440.5, 92.25), drawn at 0.985 of its size
    // about its centre and 6 pixels down: its drawn corner is not its own.
    const scale = 0.985;
    const drawnLeft = 440.5 + 360 * (1 - scale);
    const drawnTop = 92.25 + 408 * (1 - scale) + 6;
    expect(laidOutEdge(drawnLeft, { origin: 360, scale, move: 0, shift: 0, zoom: 1 })).toBeCloseTo(440.5, 6);
    expect(laidOutEdge(drawnTop, { origin: 408, scale, move: 6, shift: 0, zoom: 1 })).toBeCloseTo(92.25, 6);
  });

  it("reads the transform and the shift in the element's pixels and the edge in the screen's", () => {
    const zoom = 1.15;
    const drawn = 455.5 + (300 * (1 - 0.985) + 0.25) * zoom;
    expect(laidOutEdge(drawn, { origin: 300, scale: 0.985, move: 0, shift: 0.25, zoom })).toBeCloseTo(455.5, 6);
  });
});

function Held({ on }: { on: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useWholePixels(ref, on);
  return <div ref={ref} data-testid="box" />;
}

/** Gives the box a drawn place, as a browser's layout would: `left` and `top`
 *  move it, as they move a positioned element. */
function placeAt(left: number, top: number) {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(720);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const x = left + (parseFloat(this.style.left) || 0);
    const y = top + (parseFloat(this.style.top) || 0);
    return { left: x, top: y, x, y, width: 720, height: 816, right: x + 720, bottom: y + 816, toJSON: () => ({}) } as DOMRect;
  });
}

describe("useWholePixels", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shifts a box the browser left between pixels onto them", () => {
    placeAt(440.5, 147.25);
    render(<Held on />);
    const box = screen.getByTestId("box");
    expect(box.style.left).toBe("0.5px");
    expect(box.style.top).toBe("-0.25px");
    expect(box.getBoundingClientRect().left % 1).toBe(0);
    expect(box.getBoundingClientRect().top % 1).toBe(0);
  });

  it("follows the window: a new size is a new place, and a whole one needs no shift", () => {
    placeAt(440.5, 147.25);
    render(<Held on />);
    const box = screen.getByTestId("box");
    vi.restoreAllMocks();
    placeAt(390, 120.75);
    window.dispatchEvent(new Event("resize"));
    expect(box.style.left).toBe("");
    expect(box.style.top).toBe("0.25px");
  });

  it("holds its place when the box is measured again a hair away from half a pixel", () => {
    placeAt(440.5, 147.25);
    render(<Held on />);
    const box = screen.getByTestId("box");
    vi.restoreAllMocks();
    placeAt(440.5 - 0.00002, 157.25);
    window.dispatchEvent(new Event("resize"));
    expect(box.style.left).toBe("0.5px");
    expect(box.style.top).toBe("-0.25px");
  });

  it("measures again when the box itself changes size", () => {
    const observed: Array<() => void> = [];
    vi.stubGlobal("ResizeObserver", class {
      constructor(private readonly changed: () => void) {}
      observe() { observed.push(this.changed); }
      disconnect() { observed.length = 0; }
    });
    placeAt(440, 147.25);
    const { unmount } = render(<Held on />);
    const box = screen.getByTestId("box");
    expect(observed).toHaveLength(1);
    vi.restoreAllMocks();
    placeAt(440, 137.5);
    observed[0]();
    expect(box.style.top).toBe("0.5px");
    unmount();
    expect(observed).toHaveLength(0);
    vi.unstubAllGlobals();
  });

  it("writes nothing while off, and takes its shift back when turned off", () => {
    placeAt(440.5, 147.25);
    const { rerender } = render(<Held on={false} />);
    const box = screen.getByTestId("box");
    expect(box.getAttribute("style")).toBeNull();
    rerender(<Held on />);
    expect(box.style.left).toBe("0.5px");
    rerender(<Held on={false} />);
    expect(box.style.left).toBe("");
    expect(box.style.top).toBe("");
    window.dispatchEvent(new Event("resize"));
    expect(box.style.left).toBe("");
  });
});
