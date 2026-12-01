import { render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../../../test/reducedMotion";
import { Globe } from "./Globe";

/* The planet spins frame after frame, and holds one frame for a person who
 * asked for reduced motion. The world's shapes never arrive here: the planet
 * is drawn bare. */

vi.mock("./worldData", () => ({ loadWorld: () => new Promise(() => undefined) }));

/** Frames asked for and not yet run. */
let pending: Map<number, FrameRequestCallback>;
let nextId: number;

/** A 2d context that accepts every drawing call and remembers none. */
function blankContext() {
  const gradient = { addColorStop: () => undefined };
  return new Proxy({ fillStyle: "#000" } as Record<string, unknown>, {
    get: (target, key: string) => {
      if (key in target) return target[key];
      if (key === "createRadialGradient" || key === "createLinearGradient") return () => gradient;
      return () => undefined;
    },
    set: (target, key: string, value) => {
      target[key] = value;
      return true;
    },
  });
}

beforeEach(() => {
  pending = new Map();
  nextId = 1;
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    pending.set(nextId, callback);
    return nextId++;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => void pending.delete(id));
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} unobserve() {} });
  // d3 draws its shapes through whichever path methods it needs.
  vi.stubGlobal("Path2D", class {
    constructor() {
      return new Proxy(this, { get: () => () => undefined });
    }
  });
  HTMLCanvasElement.prototype.getContext = vi.fn(() => blankContext()) as unknown as typeof HTMLCanvasElement.prototype.getContext;
});

afterEach(() => vi.unstubAllGlobals());

/** Runs the frames asked for so far, `times` rounds over. */
function runFrames(times: number) {
  for (let round = 0; round < times; round += 1) {
    const due = [...pending.entries()];
    pending.clear();
    for (const [, callback] of due) callback(round * 16);
  }
}

describe("Globe", () => {
  it("asks for a next frame after each one, so the planet keeps turning", () => {
    setReducedMotion(false);
    render(<Globe />);

    runFrames(3);

    expect(pending.size, "a frame is waiting after three have run").toBe(1);
  });

  it("holds one frame for a person who asked for reduced motion", () => {
    setReducedMotion(true);
    render(<Globe />);

    runFrames(3);

    expect(pending.size, "nothing is waiting once the one frame has run").toBe(0);
  });
});
