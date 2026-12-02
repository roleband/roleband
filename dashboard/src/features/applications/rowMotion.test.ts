import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../../test/reducedMotion";
import type { Box } from "./motionPlay";
import { followers, planRows, RowMotion, rowTiming } from "./rowMotion";

describe("when a finish and a reopen play", () => {
  it("fills the tick first, then closes up once the copy is nearly gone", () => {
    const tokens = { fast: 120, medium: 180, slow: 260 };
    expect(rowTiming("finish", tokens)).toEqual({ closeDelay: 180, close: 140 });
    expect(rowTiming("reopen", tokens)).toEqual({ closeDelay: 60, close: 140 });
  });
});

describe("what moves when a row leaves", () => {
  const at = (top: number): Box => ({ left: 0, top, width: 300, height: 32 });

  it("moves each row back to where it was drawn, and lists the new ones", () => {
    const [a, b, c, d] = ["a", "b", "c", "d"].map(() => document.createElement("li"));
    const before = new Map([[a, at(0)], [b, at(40)], [c, at(80)]]);
    const after = new Map([[a, at(0)], [c, at(40)], [d, at(80)]]);
    const { shifts, fresh } = planRows(before, after, 1);
    expect(shifts).toEqual([{ element: c, x: 0, y: 40 }]);
    expect(fresh).toEqual([d]);
  });

  it("divides by the page's zoom", () => {
    const row = document.createElement("li");
    const { shifts } = planRows(new Map([[row, at(52)]]), new Map([[row, at(0)]]), 1.3);
    expect(shifts[0].y).toBeCloseTo(40, 6);
  });

  it("follows a block's later siblings up to its column, and nothing past it", () => {
    document.body.innerHTML = `
      <div class="col"><section id="one"><div id="steps"></div><p id="under"></p></section><section id="two"></section></div>
      <section id="outside"></section>`;
    const steps = document.getElementById("steps")!;
    expect(followers(steps, ".col").map((el) => el.id)).toEqual(["under", "two"]);
    expect(followers(steps, ".nowhere")).toEqual([]);
  });
});

describe("a ticked row in the page", () => {
  let animate: ReturnType<typeof vi.fn>;
  const boxes = new Map<Element, Box>();

  beforeEach(() => {
    document.body.innerHTML = `
      <div id="scope">
        <ul>
          <li id="r1"><button class="ui-btn-tick" id="t1"></button><span>One</span></li>
          <li id="r2"><button class="ui-btn-tick" id="t2"></button><span>Two</span></li>
          <li id="r3"><button class="ui-btn-tick" id="t3"></button><span>Three</span></li>
        </ul>
        <div id="layer"></div>
      </div>`;
    // The layer lies over the whole list, so a copy's place is its row's.
    boxes.set(document.getElementById("layer")!, { left: 0, top: 0, width: 300, height: 120 });
    ["r1", "r2", "r3"].forEach((id, n) => boxes.set(document.getElementById(id)!, { left: 0, top: n * 40, width: 300, height: 32 }));
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const b = boxes.get(this) ?? { left: 0, top: 0, width: 0, height: 0 };
      return { ...b, x: b.left, y: b.top, right: b.left + b.width, bottom: b.top + b.height, toJSON: () => b } as DOMRect;
    });
    animate = vi.fn(() => ({
      onfinish: null,
      cancel: vi.fn(),
      finish: vi.fn(),
      pause: vi.fn(),
      play: vi.fn(),
      playState: "running",
      currentTime: 0,
      startTime: 0,
      playbackRate: 1,
      effect: { getComputedTiming: () => ({ duration: 0 }), updateTiming: vi.fn() },
    }));
    Element.prototype.animate = animate as unknown as Element["animate"];
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    delete (Element.prototype as Partial<Element>).animate;
    boxes.clear();
  });

  const motion = () => new RowMotion({
    scope: () => document.getElementById("scope"),
    layer: () => document.getElementById("layer"),
    movable: (scope) => [...scope.querySelectorAll<HTMLElement>("li")],
  });

  /** The page's change: the row leaves, and the one under it rests where it stood. */
  const tickTwo = () => {
    const three = document.getElementById("r3")!;
    document.getElementById("r2")!.remove();
    boxes.set(three, { left: 0, top: 40, width: 300, height: 32 });
  };

  it("draws a copy that finishes in the row's place, hidden and inert, and closes the list up under it", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!);
    tickTwo();
    rows.settle();

    const copy = document.querySelector<HTMLElement>("#layer > [data-ghost]")!;
    expect(copy.dataset.ghost).toBe("finish");
    expect(copy.getAttribute("aria-hidden")).toBe("true");
    expect(copy.inert).toBe(true);
    expect(copy.textContent).toBe("Two");
    expect(copy.querySelector("[id]")).toBeNull();
    expect(copy.id).toBe("");
    expect(copy.querySelector<HTMLElement>(".ui-btn-tick")!.dataset.tick).toBe("fill");
    expect(copy.style.top).toBe("40px");

    const moved = animate.mock.calls.map(([frames], n) => [animate.mock.contexts[n], frames]);
    expect(moved).toEqual([[document.getElementById("r3"), { transform: ["translate(0px, 40px)", "none"] }]]);
  });

  it("under reduced motion is a cut: no copy, nothing animated, and the list the same", () => {
    setReducedMotion(true);
    const rows = motion();
    rows.finish(document.getElementById("r2")!);
    tickTwo();
    rows.settle();
    expect(document.querySelectorAll("[data-ghost]")).toHaveLength(0);
    expect(animate).not.toHaveBeenCalled();
    expect([...document.querySelectorAll("#scope li")].map((li) => li.id)).toEqual(["r1", "r3"]);
  });
});
