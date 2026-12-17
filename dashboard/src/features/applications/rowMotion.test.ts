import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../../test/reducedMotion";
import type { Box } from "../../ui/motionPlay";
import { columnAround, planRows, RowMotion, rowTiming } from "./rowMotion";

describe("when a finish and a reopen play", () => {
  const tokens = { fast: 120, medium: 180, slow: 260 };

  it("fills the tick first, then closes up once the copy is nearly gone", () => {
    expect(rowTiming("finish", tokens)).toMatchObject({ closeDelay: 180, close: 140 });
    expect(rowTiming("reopen", tokens)).toMatchObject({ closeDelay: 60, close: 140 });
  });

  it("folds a list away as a reopened row leaves, and opens it as the same moment played backwards", () => {
    const fold = rowTiming("fold", tokens);
    const unfold = rowTiming("unfold", tokens);
    expect(fold).toEqual(rowTiming("reopen", tokens));
    // Opening, what is under the list moves at once, as far and as long as it
    // rises when the list folds away.
    expect(unfold.closeDelay).toBe(0);
    expect(unfold.close).toBe(fold.close);
    // The rows come in as fast as the folded copy goes, and are in when the
    // fold would have ended: after the move has set off, never before.
    expect(unfold.fade).toBe(tokens.fast);
    expect(unfold.fadeDelay + unfold.fade).toBe(fold.closeDelay + fold.close);
    expect(unfold.fadeDelay).toBeGreaterThan(unfold.closeDelay);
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

  it("around a list, takes everything before and after it in the role page's column, past its Workspace", () => {
    document.body.innerHTML = `
      <div class="jd-grid">
        <div id="main"><p id="other"></p></div>
        <aside id="side">
          <div class="beside"><div class="app-ws">
            <section id="interviews"></section>
            <section id="next"><h2 id="title"></h2><div id="steps"></div><p id="hint"></p></section>
          </div></div>
          <dl id="pipeline"></dl>
          <div id="cv"></div>
        </aside>
      </div>`;
    const steps = document.getElementById("steps")!;
    expect(columnAround(steps).map((el) => el.id).sort()).toEqual(["cv", "hint", "interviews", "pipeline", "title"]);
  });

  it("outside the role page, stops at its Workspace column, and finds nothing outside one", () => {
    document.body.innerHTML = `
      <div class="app-ws"><section id="one"><div id="steps"></div></section><section id="two"></section></div>
      <section id="outside"></section>`;
    expect(columnAround(document.getElementById("steps")!).map((el) => el.id)).toEqual(["two"]);
    document.body.innerHTML = `<div><div id="steps"></div><p id="by"></p></div>`;
    expect(columnAround(document.getElementById("steps")!)).toEqual([]);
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

  /** The row a step is listed in, while it is. */
  const listed = (id: string) => () => document.querySelector<HTMLElement>(`#scope ul > #${id}`);

  /** The page's change: the row leaves, and the one under it rests where it stood. */
  const tickTwo = () => {
    const three = document.getElementById("r3")!;
    document.getElementById("r2")!.remove();
    boxes.set(three, { left: 0, top: 40, width: 300, height: 32 });
  };

  it("draws a copy that finishes in the row's place, hidden and inert, and closes the list up under it", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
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

  it("stops a row's closing-up still on its way when the next change leaves it where it rests", () => {
    setReducedMotion(false);
    const rows = motion();
    const three = document.getElementById("r3")!;
    // A step opens again above the third row: the list opens for it, and the
    // third row sets off from where it stood, a row lower.
    rows.reopen(null, () => null);
    const back = document.createElement("li");
    document.querySelector("#scope ul")!.prepend(back);
    boxes.set(back, { left: 0, top: 0, width: 300, height: 32 });
    boxes.set(three, { left: 0, top: 120, width: 300, height: 32 });
    rows.settle();
    expect(animate.mock.contexts).toContain(three);
    const opening = animate.mock.results[animate.mock.contexts.indexOf(three)].value as { cancel: ReturnType<typeof vi.fn> };

    // Before it has moved, held a row up as it is, the step above it is
    // ticked: its place is where it was drawn all along.
    three.style.transform = "matrix(1, 0, 0, 1, 0, -40)";
    boxes.set(three, { left: 0, top: 80, width: 300, height: 32 });
    animate.mockClear();
    rows.finish(document.getElementById("r1")!, listed("r1"));
    document.getElementById("r1")!.remove();
    boxes.set(three, { left: 0, top: 40, width: 300, height: 32 });
    rows.settle();
    expect(opening.cancel, "its old move stops, so it is drawn where it rests").toHaveBeenCalled();
    expect(animate.mock.contexts, "and no new one starts").not.toContain(three);
  });

  it("takes the copy away at once when a refused write lists the row again, and the rows under it stop where they rest", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tickTwo();
    rows.settle();
    const copy = document.querySelector<HTMLElement>("#layer > [data-ghost]")!;
    const closing = animate.mock.results[0].value as { cancel: ReturnType<typeof vi.fn> };
    rows.settle();
    expect(copy.isConnected, "a render while the row is gone keeps the copy").toBe(true);

    // The write is refused: the row is drawn again in its place.
    const again = document.createElement("li");
    again.id = "r2";
    document.getElementById("r3")!.before(again);
    boxes.set(again, { left: 0, top: 40, width: 300, height: 32 });
    boxes.set(document.getElementById("r3")!, { left: 0, top: 80, width: 300, height: 32 });
    rows.settle();
    expect(copy.isConnected, "no ticked copy over the row it shows").toBe(false);
    expect(closing.cancel, "the row under it is drawn where it rests").toHaveBeenCalled();
  });

  it("keeps the copy while the row is still listed, before the render that takes it away", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    rows.settle();
    expect(document.querySelector("#layer > [data-ghost]")).not.toBeNull();
    tickTwo();
    rows.settle();
    expect(document.querySelector("#layer > [data-ghost]")).not.toBeNull();
  });

  it("under reduced motion is a cut: no copy, nothing animated, and the list the same", () => {
    setReducedMotion(true);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tickTwo();
    rows.settle();
    expect(document.querySelectorAll("[data-ghost]")).toHaveLength(0);
    expect(animate).not.toHaveBeenCalled();
    expect([...document.querySelectorAll("#scope li")].map((li) => li.id)).toEqual(["r1", "r3"]);
  });
});

describe("a folded list in the page", () => {
  let animate: ReturnType<typeof vi.fn>;
  const boxes = new Map<Element, Box>();
  const box = (top: number, height = 32): Box => ({ left: 0, top, width: 300, height });

  beforeEach(() => {
    // The side column: a block above, the fold (its toggle, its list, the
    // layer for copies), and a block under it.
    document.body.innerHTML = `
      <div class="jd-grid"><aside>
        <section id="above"></section>
        <div id="scope">
          <button id="toggle"><svg id="arrow"></svg></button>
          <ul id="list"></ul>
          <div id="layer"></div>
        </div>
        <section id="under"></section>
      </aside></div>`;
    boxes.set(document.getElementById("above")!, box(0));
    boxes.set(document.getElementById("toggle")!, box(40));
    boxes.set(document.getElementById("layer")!, box(40, 40));
    boxes.set(document.getElementById("under")!, box(80));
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
    movable: (scope) => [...scope.querySelectorAll<HTMLElement>("#list > li, #toggle"), ...columnAround(scope)],
  });
  const list = () => document.getElementById("list")!;
  const arrow = () => document.getElementById("arrow");
  const played = () => animate.mock.calls.map(([frames, options], n) => ({
    on: (animate.mock.contexts[n] as Element).id,
    frames: frames as Record<string, string[]>,
    delay: (options as { delay?: number }).delay ?? 0,
  }));

  /** The list opens: two rows are drawn, and the block under it rests 80 px lower. */
  const opened = () => {
    list().innerHTML = `<li id="d1"></li><li id="d2"></li>`;
    boxes.set(document.getElementById("d1")!, box(80));
    boxes.set(document.getElementById("d2")!, box(120));
    boxes.set(document.getElementById("under")!, box(160));
  };
  /** The list folds: its rows go, and the block under it rises back. */
  const folded = () => {
    list().innerHTML = "";
    boxes.set(document.getElementById("under")!, box(80));
  };

  it("opening, moves what is under it down from where it stood at once, then fades its rows in, and turns the arrow", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.fold(true, null, arrow);
    opened();
    rows.settle();

    const all = played();
    expect(document.querySelectorAll("#layer > [data-ghost]"), "nothing leaves, so no copy").toHaveLength(0);
    expect(all.find((one) => one.on === "under")).toMatchObject({ frames: { transform: ["translate(0px, -80px)", "none"] }, delay: 0 });
    expect(all.filter((one) => one.frames.opacity).map((one) => one.on)).toEqual(["d1", "d2"]);
    for (const row of all.filter((one) => one.frames.opacity)) {
      expect(row.frames.opacity).toEqual(["0", "1"]);
      expect(row.delay, "the rows come in once the move is on its way").toBeGreaterThan(0);
    }
    expect(all.find((one) => one.on === "arrow")?.frames.transform).toEqual(["rotate(-90deg)", "none"]);
    expect(all.map((one) => one.on), "what did not move plays nothing").not.toContain("above");
    expect(all.map((one) => one.on)).not.toContain("toggle");
  });

  it("closing, plays the list out as a copy where it was drawn while what was under it rises once the copy is all but gone", () => {
    setReducedMotion(false);
    opened();
    const rows = motion();
    rows.fold(false, list(), arrow);
    const copy = document.querySelector<HTMLElement>("#layer > [data-ghost]")!;
    expect(copy.dataset.ghost).toBe("leave");
    expect(copy.inert).toBe(true);
    expect(copy.getAttribute("aria-hidden")).toBe("true");
    expect(copy.querySelectorAll("li")).toHaveLength(2);
    expect(copy.id, "the copy takes no id of the list's").toBe("");
    folded();
    rows.settle();

    const all = played();
    const under = all.find((one) => one.on === "under")!;
    expect(under.frames.transform).toEqual(["translate(0px, 80px)", "none"]);
    expect(under.delay, "it holds while the copy goes").toBeGreaterThan(0);
    expect(all.find((one) => one.on === "arrow")?.frames.transform).toEqual(["rotate(90deg)", "none"]);
    expect(copy.style.translate, "the layer stayed, so the copy is drawn where it was made").toBe("");
  });

  it("closing a column held at its foot, keeps the copy where the list was as the layer moves down", () => {
    setReducedMotion(false);
    opened();
    const rows = motion();
    rows.fold(false, list(), arrow);
    const copy = document.querySelector<HTMLElement>("#layer > [data-ghost]")!;
    // Held at its foot, the column grows down from its top as the list goes:
    // the block under it stays, everything above comes down by the list's height.
    list().innerHTML = "";
    for (const [id, top] of [["above", 80], ["toggle", 120], ["layer", 120]] as const) boxes.set(document.getElementById(id)!, box(top));
    rows.settle();

    expect(copy.style.translate).toBe("0px -80px");
    const all = played();
    expect(all.find((one) => one.on === "above")?.frames.transform).toEqual(["translate(0px, -80px)", "none"]);
    expect(all.find((one) => one.on === "toggle")?.frames.transform).toEqual(["translate(0px, -80px)", "none"]);
    expect(all.map((one) => one.on)).not.toContain("under");
  });

  it("a second press while the first fold plays lands at once: everything stops, the copy goes, and nothing new starts", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.fold(true, null, arrow);
    opened();
    rows.settle();
    const first = animate.mock.results.map((result) => result.value as { cancel: ReturnType<typeof vi.fn> });
    expect(first.length).toBeGreaterThan(0);
    animate.mockClear();

    rows.fold(false, list(), arrow);
    expect(document.querySelectorAll("#layer > [data-ghost]"), "no copy over the list it folds").toHaveLength(0);
    folded();
    rows.settle();
    for (const one of first) expect(one.cancel, "what the first fold played stops").toHaveBeenCalled();
    expect(animate, "and nothing new plays").not.toHaveBeenCalled();

    // Once that has landed, the next press plays again.
    rows.fold(true, null, arrow);
    opened();
    rows.settle();
    expect(animate).toHaveBeenCalled();
  });

  it("a second press while the folded copy still fades takes the copy away at once", () => {
    setReducedMotion(false);
    opened();
    const rows = motion();
    rows.fold(false, list(), arrow);
    const copy = document.querySelector<HTMLElement>("#layer > [data-ghost]")!;
    folded();
    rows.settle();
    rows.fold(true, null, arrow);
    opened();
    rows.settle();
    expect(copy.isConnected).toBe(false);
  });

  it("under reduced motion, a fold either way is a cut: no copy and nothing animated", () => {
    setReducedMotion(true);
    const rows = motion();
    rows.fold(true, null, arrow);
    opened();
    rows.settle();
    rows.fold(false, list(), arrow);
    folded();
    rows.settle();
    expect(document.querySelectorAll("[data-ghost]")).toHaveLength(0);
    expect(animate).not.toHaveBeenCalled();
  });
});

describe("a ticked row in the side column", () => {
  let animate: ReturnType<typeof vi.fn>;
  const boxes = new Map<Element, Box>();
  const box = (top: number, height = 32): Box => ({ left: 0, top, width: 300, height });

  beforeEach(() => {
    // The side column: a block above, the steps (three rows and the layer for
    // copies over them), and a block under them that is not the steps' own.
    document.body.innerHTML = `
      <div class="jd-grid"><aside>
        <section id="above"></section>
        <div id="scope">
          <ul>
            <li id="r1"><button class="ui-btn-tick"></button><span>One</span></li>
            <li id="r2"><button class="ui-btn-tick"></button><span>Two</span></li>
            <li id="r3"><button class="ui-btn-tick"></button><span>Three</span></li>
          </ul>
          <div id="layer"></div>
        </div>
        <section id="under"></section>
      </aside></div>`;
    boxes.set(document.getElementById("above")!, box(0));
    boxes.set(document.getElementById("layer")!, box(40, 120));
    ["r1", "r2", "r3"].forEach((id, n) => boxes.set(document.getElementById(id)!, box(40 + n * 40)));
    boxes.set(document.getElementById("under")!, box(160));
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
    movable: (scope) => [...scope.querySelectorAll<HTMLElement>("ul > li"), ...columnAround(scope)],
  });
  const listed = (id: string) => () => document.querySelector<HTMLElement>(`#scope ul > #${id}`);
  const played = () => animate.mock.calls.map(([frames, options], n) => ({
    on: (animate.mock.contexts[n] as Element).id,
    frames: frames as Record<string, string[]>,
    delay: (options as { delay?: number }).delay ?? 0,
    duration: (options as { duration?: number }).duration ?? 0,
  }));
  const copies = () => [...document.querySelectorAll<HTMLElement>("#layer > [data-ghost]")];

  /** Row `id` is ticked away. The column grows up from its foot when held
   *  there, so what is above the row comes down a row; else what is under it
   *  goes up a row. */
  const tick = (id: string, { held = false } = {}) => {
    const row = document.getElementById(id)!;
    const rows = [...document.querySelectorAll("#scope ul > li")];
    const at = rows.indexOf(row);
    row.remove();
    const shift = (element: Element, by: number) => {
      const was = boxes.get(element)!;
      boxes.set(element, { ...was, top: was.top + by });
    };
    if (held) {
      for (const above of [document.getElementById("above")!, document.getElementById("layer")!, ...rows.slice(0, at)]) shift(above, 40);
    } else {
      for (const under of [...rows.slice(at + 1), document.getElementById("under")!]) shift(under, -40);
    }
  };

  it("closes up the block under the steps with the rows, though it is outside them", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tick("r2");
    rows.settle();

    const all = played();
    const three = all.find((one) => one.on === "r3")!;
    const under = all.find((one) => one.on === "under")!;
    expect(under.frames.transform).toEqual(["translate(0px, 40px)", "none"]);
    expect({ delay: under.delay, duration: under.duration }, "on the rows' own timing").toEqual({ delay: three.delay, duration: three.duration });
    expect(all.map((one) => one.on), "what did not move plays nothing").not.toContain("above");
    expect(copies()[0].style.translate, "the layer stayed, so the copy is where it was made").toBe("");
  });

  it("held at its foot, brings what is above the row down from where it stood, and keeps the copy where the row was", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tick("r2", { held: true });
    rows.settle();

    const all = played();
    expect(all.find((one) => one.on === "above")?.frames.transform).toEqual(["translate(0px, -40px)", "none"]);
    expect(all.find((one) => one.on === "r1")?.frames.transform).toEqual(["translate(0px, -40px)", "none"]);
    expect(all.map((one) => one.on), "what is under it stays").not.toContain("under");
    expect(all.map((one) => one.on)).not.toContain("r3");
    expect(copies()[0].style.translate).toBe("0px -40px");
  });

  it("held at its foot, a second tick while the first copy still fades keeps both copies where their rows were", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r3")!, listed("r3"));
    tick("r3", { held: true });
    rows.settle();
    const [first] = copies();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tick("r2", { held: true });
    rows.settle();

    const [, second] = copies();
    expect(first.style.translate, "the first copy is held through both moves").toBe("0px -80px");
    expect(second.style.translate).toBe("0px -40px");
    expect(second.textContent).toBe("Two");
  });

  it("opens the side column for a step opened again, moving the block under the steps down", () => {
    setReducedMotion(false);
    const rows = motion();
    const back = document.createElement("li");
    back.id = "r4";
    rows.reopen(null, () => back);
    document.querySelector("#scope ul")!.append(back);
    boxes.set(back, box(160));
    boxes.set(document.getElementById("under")!, box(200));
    rows.settle();

    const all = played();
    expect(all.find((one) => one.on === "under")?.frames.transform).toEqual(["translate(0px, -40px)", "none"]);
    expect(all.find((one) => one.on === "r4")?.frames.opacity).toEqual(["0", "1"]);
  });

  it("a refused write stops the block under the steps where it rests too", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tick("r2");
    rows.settle();
    const under = animate.mock.results[animate.mock.contexts.indexOf(document.getElementById("under"))].value as { cancel: ReturnType<typeof vi.fn> };
    rows.settle();

    const again = document.createElement("li");
    again.id = "r2";
    document.getElementById("r3")!.before(again);
    boxes.set(again, box(80));
    boxes.set(document.getElementById("r3")!, box(120));
    boxes.set(document.getElementById("under")!, box(160));
    rows.settle();
    expect(under.cancel).toHaveBeenCalled();
  });

  it("under reduced motion is a cut there too: no copy, nothing moved or held", () => {
    setReducedMotion(true);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, listed("r2"));
    tick("r2", { held: true });
    rows.settle();
    expect(copies()).toHaveLength(0);
    expect(animate).not.toHaveBeenCalled();
  });
});

describe("a column held at its foot moves the block that holds the steps", () => {
  let animate: ReturnType<typeof vi.fn>;
  const boxes = new Map<Element, Box>();
  const box = (top: number, height = 32): Box => ({ left: 0, top, width: 300, height });

  beforeEach(() => {
    // The side column: a block with a caption and the steps in it, its own
    // hairline at its top edge, and a block under it.
    document.body.innerHTML = `
      <div class="jd-grid"><aside>
        <div id="block">
          <h2 id="head"></h2>
          <div id="scope">
            <ul>
              <li id="r1"><button class="ui-btn-tick"></button><span>One</span></li>
              <li id="r2"><button class="ui-btn-tick"></button><span>Two</span></li>
              <li id="r3"><button class="ui-btn-tick"></button><span>Three</span></li>
            </ul>
            <div id="layer"></div>
          </div>
        </div>
        <section id="under"></section>
      </aside></div>`;
    boxes.set(document.getElementById("block")!, box(0, 160));
    boxes.set(document.getElementById("head")!, box(0));
    boxes.set(document.getElementById("layer")!, box(40, 120));
    ["r1", "r2", "r3"].forEach((id, n) => boxes.set(document.getElementById(id)!, box(40 + n * 40)));
    boxes.set(document.getElementById("under")!, box(160));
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
    movable: (scope) => [...scope.querySelectorAll<HTMLElement>("ul > li"), ...columnAround(scope)],
  });
  const played = () => animate.mock.calls.map(([frames, options], n) => ({
    on: (animate.mock.contexts[n] as HTMLElement).id || (animate.mock.contexts[n] as HTMLElement).dataset.ghost,
    frames: frames as Record<string, string[]>,
    delay: (options as { delay?: number }).delay ?? 0,
    duration: (options as { duration?: number }).duration ?? 0,
  }));

  /** The second row is ticked with the column held at its foot: the block
   *  comes down a row, its caption, the layer and the row above it with it;
   *  the row under it stays where it was drawn. */
  const tickHeld = () => {
    document.getElementById("r2")!.remove();
    for (const [id, top] of [["block", 40], ["head", 40], ["layer", 80], ["r1", 80], ["r3", 120]] as const) {
      boxes.set(document.getElementById(id)!, { ...boxes.get(document.getElementById(id)!)!, top });
    }
  };

  it("brings the whole block down from where it stood, so its hairline goes with its caption", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, () => document.querySelector("#scope ul > #r2"));
    tickHeld();
    rows.settle();

    const all = played();
    const block = all.find((one) => one.on === "block")!;
    expect(block.frames.transform).toEqual(["translate(0px, -40px)", "none"]);
    expect(all.map((one) => one.on), "what moves with the block plays nothing of its own").not.toContain("head");
    expect(all.map((one) => one.on)).not.toContain("r1");
    // The row under the ticked one stayed where it was drawn: within the
    // travelling block it goes the other way, on the same timing.
    const three = all.find((one) => one.on === "r3")!;
    expect(three.frames.transform).toEqual(["translate(0px, 40px)", "none"]);
    expect({ delay: three.delay, duration: three.duration }).toEqual({ delay: block.delay, duration: block.duration });
    expect(all.map((one) => one.on)).not.toContain("under");
  });

  it("holds the copy where the row was while the block travels under it", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, () => document.querySelector("#scope ul > #r2"));
    tickHeld();
    rows.settle();

    const copy = document.querySelector<HTMLElement>("#layer > [data-ghost]")!;
    // Its layer was drawn a row lower, so it is held a row up...
    expect(copy.style.translate).toBe("0px -40px");
    // ...and against the block's move it plays the same move the other way.
    const counter = played().find((one) => one.on === "finish")!;
    const block = played().find((one) => one.on === "block")!;
    expect(counter.frames.transform).toEqual(["translate(0px, 40px)", "none"]);
    expect({ delay: counter.delay, duration: counter.duration }).toEqual({ delay: block.delay, duration: block.duration });
  });

  it("a block that stays where it stood plays nothing, and its rows close up on their own", () => {
    setReducedMotion(false);
    const rows = motion();
    rows.finish(document.getElementById("r2")!, () => document.querySelector("#scope ul > #r2"));
    document.getElementById("r2")!.remove();
    boxes.set(document.getElementById("r3")!, box(80));
    boxes.set(document.getElementById("under")!, box(120));
    rows.settle();

    const all = played();
    expect(all.map((one) => one.on)).not.toContain("block");
    expect(all.find((one) => one.on === "r3")?.frames.transform).toEqual(["translate(0px, 40px)", "none"]);
    expect(all.find((one) => one.on === "under")?.frames.transform).toEqual(["translate(0px, 40px)", "none"]);
    expect(all.map((one) => one.on), "nor does the copy").not.toContain("finish");
  });
});
