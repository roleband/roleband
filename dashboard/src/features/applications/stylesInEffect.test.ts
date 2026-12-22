import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stylesInEffect } from "./stylesInEffect";

/* jsdom loads no stylesheet, so the page's links and the sheets in effect are
 * stood in for: a link's `sheet` is there once it has loaded, and
 * `document.styleSheets` holds those the page is drawn with. */

const sheet = () => ({}) as CSSStyleSheet;
let inEffect: CSSStyleSheet[] = [];

function link(loaded: CSSStyleSheet | null) {
  const element = document.createElement("link");
  element.rel = "stylesheet";
  Object.defineProperty(element, "sheet", { value: loaded });
  document.head.append(element);
}

/** Whether the wait is over once `ms` have passed. */
async function overAfter(ms: number) {
  let over = false;
  void stylesInEffect().then(() => { over = true; });
  await vi.advanceTimersByTimeAsync(ms);
  return () => over;
}

beforeEach(() => {
  vi.useFakeTimers();
  inEffect = [];
  vi.spyOn(document, "styleSheets", "get").mockImplementation(() => inEffect as unknown as StyleSheetList);
});
afterEach(() => {
  document.head.querySelectorAll('link[rel="stylesheet"]').forEach((one) => one.remove());
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("waiting for the stylesheets that have loaded to be in effect", () => {
  it("waits while a loaded sheet is held back, and no longer", async () => {
    const own = sheet();
    link(own);
    const over = await overAfter(200);
    expect(over()).toBe(false);
    inEffect = [own];
    await vi.advanceTimersByTimeAsync(20);
    expect(over()).toBe(true);
  });

  it("does not wait for a sheet still loading, or one that failed: neither says when it will be there", async () => {
    const own = sheet();
    link(own);
    link(null);
    inEffect = [own];
    expect((await overAfter(0))()).toBe(true);
  });

  it("gives up on a sheet held back for good, so the screen is drawn all the same", async () => {
    link(sheet());
    const over = await overAfter(1_900);
    expect(over()).toBe(false);
    await vi.advanceTimersByTimeAsync(200);
    expect(over()).toBe(true);
  });
});
