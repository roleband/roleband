/* Layout facts a person sees and a centre-to-centre check does not: whether
 * something is cut off, and whether two things sit on top of each other.
 *
 * Both work from the boxes the browser laid out, so they hold whatever the
 * words, the language or the font: a column sized by hand to one label passes
 * a centre check and fails these once a longer label lands in it. */

import { expect, type Locator } from "@playwright/test";

export interface Edges {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/** How many pixels of the element the viewport, or a box that clips it, hides
 *  on each side. All zeros means the whole element can be seen.
 *
 *  A box clips only the descendants whose containing blocks run through it:
 *  an absolutely placed child escapes a clipping parent that is not
 *  positioned, a fixed one escapes everything but a transformed or filtered
 *  ancestor, and an element in the top layer (an open popover, a modal
 *  dialog) escapes every ancestor. */
export async function hiddenEdges(locator: Locator): Promise<Edges> {
  return locator.evaluate((el) => {
    const style = (node: Element) => getComputedStyle(node);
    const boundsFixed = (s: CSSStyleDeclaration) =>
      s.transform !== "none" ||
      // The individual transform properties count on their own, at an identity value too.
      s.scale !== "none" ||
      s.translate !== "none" ||
      s.rotate !== "none" ||
      s.filter !== "none" ||
      (s.backdropFilter ?? "none") !== "none" ||
      s.perspective !== "none" ||
      /paint|layout|strict|content/.test(s.contain) ||
      /transform|filter|perspective/.test(s.willChange);
    const containingBlock = (node: Element): Element | null => {
      const position = style(node).position;
      let up = node.parentElement;
      if (position === "fixed") {
        while (up && !boundsFixed(style(up))) up = up.parentElement;
        return up;
      }
      if (position === "absolute") {
        while (up && style(up).position === "static" && !boundsFixed(style(up))) up = up.parentElement;
        return up;
      }
      return up;
    };
    const inTopLayer = (node: Element) => {
      try {
        return node.matches(":popover-open, :modal");
      } catch {
        return false;
      }
    };

    const rect = el.getBoundingClientRect();
    const clip = { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
    // The body's overflow is the viewport's, counted above, only while the
    // root's is visible on both axes; otherwise the body clips like any box.
    const root = style(document.documentElement);
    const bodyIsViewport = root.overflowX === "visible" && root.overflowY === "visible";
    let node: Element = el;
    while (!inTopLayer(node)) {
      const block = containingBlock(node);
      if (!block || block === document.documentElement) break;
      if (block === document.body && bodyIsViewport) break;
      const s = style(block);
      const paint = /paint|strict|content/.test(s.contain);
      const box = block.getBoundingClientRect();
      // `client*` is the untransformed box; the bounding rect is the painted
      // one. A scaled box scales its border and content by the same factor.
      const html = block as HTMLElement;
      const sx = html.offsetWidth ? box.width / html.offsetWidth : 1;
      const sy = html.offsetHeight ? box.height / html.offsetHeight : 1;
      const left = box.left + block.clientLeft * sx;
      const top = box.top + block.clientTop * sy;
      if (paint || s.overflowX !== "visible") {
        clip.left = Math.max(clip.left, left);
        clip.right = Math.min(clip.right, left + block.clientWidth * sx);
      }
      if (paint || s.overflowY !== "visible") {
        clip.top = Math.max(clip.top, top);
        clip.bottom = Math.min(clip.bottom, top + block.clientHeight * sy);
      }
      node = block;
    }
    const side = (n: number) => Math.max(0, Math.round(n));
    return {
      left: side(clip.left - rect.left),
      right: side(rect.right - clip.right),
      top: side(clip.top - rect.top),
      bottom: side(rect.bottom - clip.bottom),
    };
  });
}

/** How many pixels at the top of the element are hidden, read down its middle:
 *  by something painted over it (a pinned bar or column head) or by the window's
 *  top edge. 0 when its top edge shows. A clip `hiddenEdges` counts is not this:
 *  a pinned head is no clipping box, it only paints on top. */
export async function coveredTop(locator: Locator): Promise<number> {
  return locator.evaluate((el) => {
    const box = el.getBoundingClientRect();
    const x = box.left + box.width / 2;
    // Each sample sits half a pixel into the row of pixels it stands for, from
    // the element's own top edge, so a top at a fraction of a pixel reads 0
    // when it shows.
    for (let row = 0; box.top + row < box.bottom; row += 1) {
      const y = box.top + row + 0.5;
      const hit = y >= 0 ? document.elementFromPoint(x, y) : null;
      if (hit && el.contains(hit)) return row;
    }
    return Math.round(box.height);
  });
}

/** Fails, naming the sides, unless the whole element can be seen. */
export async function expectFullyVisible(locator: Locator, what: string) {
  await expect(locator).toBeVisible();
  expect(await hiddenEdges(locator), `${what}: pixels hidden on each side`).toEqual({
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
  });
}

interface Laid {
  what: string;
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/** Every visible element `selector` matches inside `scope`, named by its text
 *  or its accessible label, with the box the browser gave it. */
export async function laidOut(scope: Locator, selector: string): Promise<Laid[]> {
  return scope.evaluate((root, sel) => {
    return [...root.querySelectorAll(sel)]
      .filter((el) => {
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
      })
      .map((el) => {
        const r = el.getBoundingClientRect();
        const name = el.getAttribute("aria-label") ?? el.textContent?.trim() ?? "";
        return {
          what: `${el.tagName.toLowerCase()}.${[...el.classList].join(".")} "${name.slice(0, 40)}"`,
          left: r.left,
          right: r.right,
          top: r.top,
          bottom: r.bottom,
        };
      });
  }, selector);
}

/** Every pair of the elements whose boxes cross, by more than half a pixel
 *  each way. An empty list means nothing sits on anything else. */
export function overlapping(boxes: Laid[]): string[] {
  const out: string[] = [];
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      const x = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (x > 0.5 && y > 0.5) out.push(`${a.what} × ${b.what} (${Math.round(x)}px)`);
    }
  }
  return out;
}

/** As near a whole pixel as layout can put an edge: it keeps a length in
 *  64ths of the element's own pixel, and a magnified element's is larger. */
export const WHOLE = 0.02;

/** How far the element's top left corner stands from a whole pixel on each
 *  axis, once its own animations have ended, and whether it was shifted there
 *  (`left` or `top` written on it). Off the pixels the page stands on, a box
 *  is drawn soft on a screen that is not a whole multiple of them. */
export async function offWholePixels(locator: Locator): Promise<{ x: number; y: number; shifted: boolean }> {
  return locator.evaluate(async (el) => {
    await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => undefined)));
    const box = el.getBoundingClientRect();
    const off = (at: number) => Math.abs(at - Math.round(at));
    const style = (el as HTMLElement).style;
    return { x: off(box.left), y: off(box.top), shifted: style.left !== "" || style.top !== "" };
  });
}

/** The element's left and top edges after each of three growths of its
 *  content, first the edges before any. A box that holds its place answers
 *  the same pair four times, each on whole pixels. */
export async function edgesWhileGrowing(locator: Locator): Promise<string[]> {
  const read = () =>
    locator.evaluate(async (el) => {
      // Two frames: the size change is observed in the first and answered before the second.
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      const box = el.getBoundingClientRect();
      return `${box.left}, ${box.top}`;
    });
  const edges = [await read()];
  for (let step = 0; step < 3; step++) {
    await locator.evaluate((el) => {
      const more = document.createElement("div");
      more.style.height = "20px";
      el.append(more);
    });
    edges.push(await read());
  }
  return edges;
}
