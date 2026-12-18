import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../../test/reducedMotion";

/* motion's `animate` stands in for the browser's Web Animations: each call is
 * recorded with the element and what it plays, and finished by hand. */
const calls: { element: Element; frames: Record<string, string[]>; delay: number; finish: () => void }[] = [];
vi.mock("motion/mini", () => ({
  animate: (element: Element, frames: Record<string, string[]>, options: { delay?: number }) => {
    let finish!: () => void;
    const finished = new Promise<void>((resolve) => {
      finish = resolve;
    });
    calls.push({ element, frames, delay: (options.delay ?? 0) * 1000, finish });
    return { cancel: () => finish(), then: (done: () => void) => finished.then(done) };
  },
}));

const { glideRows, readRows } = await import("./useListGlide");

/* jsdom lays nothing out: each element's drawn box is set by hand, in window
 * pixels, as a browser would report it. */
const boxes = new Map<Element, { top: number; height: number; left: number; width: number }>();
function drawAt(element: Element, top: number, { height = 68, left = 0, width = 800 } = {}) {
  boxes.set(element, { top, height, left, width });
}
function rect(element: Element): DOMRect {
  const box = boxes.get(element) ?? { top: 0, height: 0, left: 0, width: 0 };
  return {
    ...box, x: box.left, y: box.top, right: box.left + box.width, bottom: box.top + box.height,
    toJSON: () => box,
  } as DOMRect;
}

function row(id: number): HTMLElement {
  const element = document.createElement("div");
  element.className = "job-row";
  element.dataset.jobId = String(id);
  element.textContent = `Role ${id}`;
  return element;
}

const playedOn = (element: Element) => calls.filter((call) => call.element === element);
const frames = (element: Element) => Object.assign({}, ...playedOn(element).map((call) => call.frames));

describe("a job list gliding into a new answer", () => {
  const animate = Element.prototype.animate;
  const getRect = Element.prototype.getBoundingClientRect;
  let host: HTMLElement;
  let scroller: HTMLElement;

  beforeEach(() => {
    calls.length = 0;
    boxes.clear();
    setReducedMotion(false);
    Element.prototype.animate = vi.fn();
    Element.prototype.getBoundingClientRect = function (this: Element) {
      return rect(this);
    };
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(function (this: HTMLElement) {
      return boxes.get(this)?.width ?? 0;
    });
    document.body.innerHTML = `<main id="scroller"><div id="host"></div></main>`;
    scroller = document.getElementById("scroller")!;
    host = document.getElementById("host")!;
    drawAt(scroller, 0, { height: 700 });
    drawAt(host, 100, { height: 2000 });
  });
  afterEach(() => {
    Element.prototype.animate = animate;
    Element.prototype.getBoundingClientRect = getRect;
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("slides a row that stays from where it stood, fades out one that left, and raises the new ones in turn", () => {
    const [a, b, c] = [1, 2, 3].map(row);
    host.append(a, b, c);
    [a, b, c].forEach((element, i) => drawAt(element, 100 + i * 68));
    const before = readRows(host, scroller);

    // The filter keeps 3, drops 1 and 2, and brings 4 and 5.
    const [d, e] = [4, 5].map(row);
    a.remove();
    b.remove();
    host.append(d, e);
    drawAt(c, 100);
    drawAt(d, 168);
    drawAt(e, 236);
    glideRows(host, before, scroller);

    expect(frames(c)).toEqual({ transform: ["translateY(136px)", "none"] });
    expect(frames(d)).toEqual({ opacity: ["0", "1"], transform: ["translateY(6px)", "none"] });
    expect(frames(e)).toEqual({ opacity: ["0", "1"], transform: ["translateY(6px)", "none"] });
    // Hidden from the first frame, then each a beat after the one before.
    expect(d.style.opacity).toBe("0");
    expect(playedOn(e)[0].delay).toBeGreaterThan(playedOn(d)[0].delay);

    const ghosts = [...host.querySelectorAll<HTMLElement>("[data-ghost]")];
    expect(ghosts.map((ghost) => ghost.textContent)).toEqual(["Role 1", "Role 2"]);
    for (const ghost of ghosts) {
      expect(ghost.getAttribute("aria-hidden")).toBe("true");
      expect(ghost.inert).toBe(true);
      // Never counted as a row of the list.
      expect(ghost.dataset.jobId).toBeUndefined();
      expect(frames(ghost)).toEqual({ opacity: ["1", "0"] });
    }
    expect(ghosts.map((ghost) => ghost.style.top)).toEqual(["0px", "68px"]);
    expect(host.querySelectorAll(".job-row[data-job-id]")).toHaveLength(3);
  });

  it("takes a ghost away once its fade ends, and leaves no row dimmed", async () => {
    const [a, b] = [1, 2].map(row);
    host.append(a);
    drawAt(a, 100);
    const before = readRows(host, scroller);
    a.remove();
    host.append(b);
    drawAt(b, 100);
    glideRows(host, before, scroller);

    for (const call of calls) call.finish();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(host.querySelectorAll("[data-ghost]")).toHaveLength(0);
    expect(b.style.opacity).toBe("");
  });

  it("reads places against the list, so a scroll between the two reads moves no row", () => {
    const [a, b] = [1, 2].map(row);
    host.append(a, b);
    drawAt(a, 100);
    drawAt(b, 168);
    const before = readRows(host, scroller);
    // The page clamps 300px up as the list gets shorter: everything moves with it.
    drawAt(host, -200, { height: 2000 });
    drawAt(a, -200);
    drawAt(b, -132);
    glideRows(host, before, scroller);
    expect(calls).toEqual([]);
  });

  it("divides a move by the page's zoom", () => {
    const a = row(1);
    const b = row(2);
    host.append(a, b);
    // Drawn 1.25 times its laid-out width.
    drawAt(host, 100, { height: 2000, width: 1000 });
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(function (this: HTMLElement) {
      return this === host ? 800 : 640;
    });
    drawAt(a, 100);
    drawAt(b, 185);
    const before = readRows(host, scroller);
    a.remove();
    drawAt(b, 100);
    glideRows(host, before, scroller);
    expect(frames(b)).toEqual({ transform: ["translateY(68px)", "none"] });
  });

  it("leaves rows off screen where they rest, unanimated and uncopied", () => {
    const near = row(1);
    const far = row(2);
    host.append(near, far);
    drawAt(near, 100);
    drawAt(far, 1500);
    const before = readRows(host, scroller);
    near.remove();
    far.remove();
    const arriving = row(3);
    const below = row(4);
    host.append(arriving, below);
    drawAt(arriving, 100);
    drawAt(below, 1600);
    glideRows(host, before, scroller);

    expect(playedOn(below)).toEqual([]);
    expect(playedOn(arriving)).not.toEqual([]);
    expect([...host.querySelectorAll("[data-ghost]")].map((ghost) => ghost.textContent)).toEqual(["Role 1"]);
  });

  it("fades a leaving row's copy in a stand-in for its list: where the list stood, as wide, with its row metrics", async () => {
    const list = document.createElement("div");
    list.className = "job-list";
    list.style.setProperty("--row-cols", "minmax(0, 1fr) 128px 94px");
    list.style.setProperty("--row-line-1", "20px");
    list.style.setProperty("--row-line-2", "16px");
    host.append(list);
    drawAt(list, 140, { height: 300, left: 10, width: 700 });
    const [a, b] = [1, 2].map(row);
    list.append(a, b);
    drawAt(a, 176, { left: 10, width: 700 });
    drawAt(b, 244, { left: 10, width: 700 });
    const before = readRows(host, scroller);
    // The answer has no rows: the list goes with them.
    list.remove();
    glideRows(host, before, scroller);

    const [layer] = host.querySelectorAll<HTMLElement>(":scope > [data-ghost-layer]");
    expect(layer.style.top).toBe("40px");
    expect(layer.style.left).toBe("10px");
    expect(layer.style.width).toBe("700px");
    expect(layer.style.position).toBe("absolute");
    expect(layer.style.containerType).toBe("inline-size");
    expect(layer.style.getPropertyValue("--row-cols")).toBe("minmax(0, 1fr) 128px 94px");
    expect(layer.style.getPropertyValue("--row-line-1")).toBe("20px");
    expect(layer.style.getPropertyValue("--row-line-2")).toBe("16px");
    expect(layer.inert).toBe(true);
    // The copies stand where the rows were drawn, against the stand-in.
    const ghosts = [...layer.querySelectorAll<HTMLElement>("[data-ghost]")];
    expect(ghosts.map((ghost) => [ghost.textContent, ghost.style.top, ghost.style.left])).toEqual([
      ["Role 1", "36px", "0px"],
      ["Role 2", "104px", "0px"],
    ]);

    // It goes with the last of its copies.
    const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
    playedOn(ghosts[0])[0].finish();
    await settle();
    expect(layer.isConnected).toBe(true);
    playedOn(ghosts[1])[0].finish();
    await settle();
    expect(host.querySelector("[data-ghost-layer]")).toBeNull();
  });

  it("starts a row still gliding from the answer before where it is drawn", () => {
    const a = row(1);
    host.append(a);
    // At the read it rests at the host's top, drawn 68px below by a glide.
    a.style.transform = "matrix(1, 0, 0, 1, 0, 68)";
    drawAt(a, 168);
    const before = readRows(host, scroller);
    // The answer comes with the glide 20px from its end; the row's place is
    // unchanged.
    a.style.transform = "matrix(1, 0, 0, 1, 0, 20)";
    drawAt(a, 120);
    glideRows(host, before, scroller);
    expect(frames(a)).toEqual({ transform: ["translateY(20px)", "none"] });
  });

  it("is a cut under reduced motion", () => {
    setReducedMotion(true);
    const [a, b] = [1, 2].map(row);
    host.append(a);
    drawAt(a, 100);
    const before = readRows(host, scroller);
    a.remove();
    host.append(b);
    drawAt(b, 100);
    glideRows(host, before, scroller);
    expect(calls).toEqual([]);
    expect(host.querySelectorAll("[data-ghost]")).toHaveLength(0);
    expect(b.style.opacity).toBe("");
  });
});
