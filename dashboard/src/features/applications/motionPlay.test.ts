import { describe, expect, it } from "vitest";
import { easeAt, moved, offsetBetween, overlaps, parseBezier, parseDuration, translationOf, within } from "./motionPlay";

describe("the motion tokens, read as the stylesheet writes them", () => {
  it("reads a time in ms or s, and keeps the fallback for anything else", () => {
    expect(parseDuration("120ms", 1)).toBe(120);
    expect(parseDuration(" 0.26s ", 1)).toBe(260);
    expect(parseDuration("", 180)).toBe(180);
    expect(parseDuration("var(--x)", 180)).toBe(180);
    expect(parseDuration("-5ms", 180)).toBe(180);
  });

  it("reads a cubic-bezier as its four numbers", () => {
    expect(parseBezier("cubic-bezier(0.22, 1, 0.36, 1)", [0, 0, 1, 1])).toEqual([0.22, 1, 0.36, 1]);
    expect(parseBezier("ease-out", [0, 0, 1, 1])).toEqual([0, 0, 1, 1]);
    expect(parseBezier("cubic-bezier(0.2, 1)", [0, 0, 1, 1])).toEqual([0, 0, 1, 1]);
    expect(parseBezier("cubic-bezier(0.34, 1.56, 0.64, 1)", [0, 0, 1, 1]), "a y may overshoot").toEqual([0.34, 1.56, 0.64, 1]);
  });

  it("keeps the fallback for a place left empty or an x outside 0 to 1, as CSS does", () => {
    expect(parseBezier("cubic-bezier(, 1, 0.36, 1)", [0, 0, 1, 1])).toEqual([0, 0, 1, 1]);
    expect(parseBezier("cubic-bezier(0.22, 1, 0.36, )", [0, 0, 1, 1])).toEqual([0, 0, 1, 1]);
    expect(parseBezier("cubic-bezier(1.2, 1, 0.36, 1)", [0, 0, 1, 1])).toEqual([0, 0, 1, 1]);
    expect(parseBezier("cubic-bezier(0.22, 1, -0.1, 1)", [0, 0, 1, 1])).toEqual([0, 0, 1, 1]);
  });
});

describe("how far an ease has gone", () => {
  it("is the time itself on a straight curve, and starts and ends where the time does", () => {
    for (const time of [0, 0.25, 0.5, 0.9, 1]) expect(easeAt([0, 0, 1, 1], time)).toBeCloseTo(time, 5);
    expect(easeAt([0.22, 1, 0.36, 1], 0)).toBe(0);
    expect(easeAt([0.22, 1, 0.36, 1], 1)).toBe(1);
    expect(easeAt([0.22, 1, 0.36, 1], -0.2)).toBe(0);
    expect(easeAt([0.22, 1, 0.36, 1], 1.4)).toBe(1);
  });

  it("follows the curve between: CSS's ease is 80% of the way at half its time, an ease-out further on early", () => {
    expect(easeAt([0.25, 0.1, 0.25, 1], 0.5)).toBeCloseTo(0.8024, 3);
    expect(easeAt([0.22, 1, 0.36, 1], 0.2)).toBeGreaterThan(0.5);
    expect(easeAt([0.42, 0, 1, 1], 0.2), "an ease-in is behind its time").toBeLessThan(0.2);
  });
});

describe("an offset between two screen boxes", () => {
  const first = { left: 100, top: 400, width: 260, height: 90 };
  const last = { left: 490, top: 140, width: 260, height: 90 };

  it("is the screen distance back to the start, in the element's own pixels", () => {
    expect(offsetBetween(first, last, 1)).toEqual({ x: -390, y: 260 });
  });

  it("is divided by the zoom, so a magnified page does not overshoot its start", () => {
    // At zoom 1.3 a translate of 300 element pixels covers 390 screen pixels.
    const at = offsetBetween(first, last, 1.3);
    expect(at.x).toBeCloseTo(-300, 6);
    expect(at.y).toBeCloseTo(200, 6);
  });

  it("counts half a pixel or less as no move", () => {
    expect(moved(first, { ...first, left: 100.4 })).toBe(false);
    expect(moved(first, { ...first, top: 401 })).toBe(true);
  });
});

describe("a computed transform's translation", () => {
  it("reads 2D and 3D matrices, and none as nothing", () => {
    expect(translationOf("none")).toEqual({ x: 0, y: 0 });
    expect(translationOf("matrix(1, 0, 0, 1, 12.5, -40)")).toEqual({ x: 12.5, y: -40 });
    expect(translationOf("matrix3d(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 7, 8, 0, 1)")).toEqual({ x: 7, y: 8 });
  });
});

describe("a box within a frame", () => {
  const frame = { left: 0, top: 100, width: 800, height: 500 };

  it("holds a box wholly inside, and refuses one cut by any edge", () => {
    expect(within({ left: 10, top: 120, width: 200, height: 80 }, frame)).toBe(true);
    expect(within({ left: 700, top: 120, width: 200, height: 80 }, frame)).toBe(false);
    expect(within({ left: 10, top: 60, width: 200, height: 80 }, frame)).toBe(false);
    expect(within({ left: 10, top: 560, width: 200, height: 80 }, frame)).toBe(false);
  });

  it("overlaps a frame with any part of it, and not when it only touches the edge", () => {
    expect(overlaps({ left: 700, top: 120, width: 200, height: 80 }, frame)).toBe(true);
    expect(overlaps({ left: 800, top: 120, width: 200, height: 80 }, frame)).toBe(false);
    expect(overlaps({ left: 10, top: 20, width: 200, height: 80 }, frame)).toBe(false);
    expect(overlaps({ left: 10, top: 590, width: 200, height: 80 }, frame)).toBe(true);
  });
});
