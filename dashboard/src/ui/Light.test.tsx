import { act, render } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../test/reducedMotion";
import { Light } from "./Light";
import sheet from "./light.json";
import { GREETS, LOOKS_ABOUT, STANDS, walk, type LightScene } from "./lightScenes";

const figure = () => document.querySelector<HTMLElement>(".ui-light-figure")!;
const frame = () => Number(figure().style.getPropertyValue("--light-frame"));
const column = () => Number(figure().style.getPropertyValue("--light-column"));
const pass = (ms: number) => act(() => vi.advanceTimersByTime(ms));
const { calm, greet, look } = sheet.clips;
const lasts = (clip: { frames: number[][] }) => clip.frames.reduce((sum, [, ms]) => sum + ms, 0);

function setTab(visibility: "hidden" | "visible") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(document, "visibilityState");
});

describe("Light", () => {
  it("greets once, frame by frame, and then only blinks", () => {
    render(<Light scene={GREETS} />);
    for (const [index, ms] of greet.frames) {
      expect(frame()).toBe(index);
      pass(ms);
    }
    const seen = new Set<number>();
    for (let at = 0; at < 3 * lasts(calm); at += 50) {
      seen.add(frame());
      pass(50);
    }
    expect([...seen].sort()).toEqual(calm.frames.map(([index]) => index).sort());
  });

  it("holds one picture under reduced motion, with nothing left to run", () => {
    setReducedMotion(true);
    render(<Light scene={LOOKS_ABOUT} />);
    expect(frame()).toBe(calm.still);
    expect(vi.getTimerCount()).toBe(0);
    pass(2 * lasts(look));
    expect(frame()).toBe(calm.still);
  });

  it("stands still while its tab is hidden, and goes on when it is shown", () => {
    render(<Light scene={GREETS} />);
    pass(greet.frames[0][1]);
    setTab("hidden");
    expect(vi.getTimerCount()).toBe(0);
    pass(10_000);
    expect(frame()).toBe(greet.frames[1][0]);
    setTab("visible");
    pass(greet.frames[1][1]);
    expect(frame()).toBe(greet.frames[2][0]);
  });

  it("walks a square at a time and starts the next scene from where he stands", () => {
    const goes: LightScene = (from) => ({ ...STANDS(from), opening: walk(from, 6), rest: STANDS(6).rest });
    const { rerender } = render(<Light scene={goes} />);
    const places = [column()];
    for (let n = 0; n < 20; n++) {
      pass(sheet.clips["walk-right"].frames[0][1] / 2);
      places.push(column());
    }
    expect(places.slice(0, 6)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(new Set(places.slice(6))).toEqual(new Set([6]));
    rerender(<Light scene={GREETS} />);
    expect(column()).toBe(6);
  });

  it("leaves no timer behind when he goes", () => {
    const { unmount } = render(<Light scene={STANDS} />);
    expect(vi.getTimerCount()).toBe(1);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("is cut from the sheet at the size of its frames", () => {
    const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "Light.css"), "utf8");
    const { width, height } = sheet.frame;
    expect(css).toContain(`width: calc(${width} * var(--light-square))`);
    expect(css).toContain(`height: calc(${height} * var(--light-square))`);
    expect(css.match(/calc\(-\d+ \* var\(--light-square\) \* var\(--light-frame, 0\)\)/g))
      .toEqual(Array(2).fill(`calc(-${width} * var(--light-square) * var(--light-frame, 0))`));
  });
});
