import { RefObject, useLayoutEffect } from "react";

/* A box the browser places for us can land on a fraction of a pixel: half
 * the free space around a centred window is rarely whole, its own height is
 * not either, and a distance in window units is a fraction too. The page
 * behind stands on whole pixels. On a screen that does not draw a pixel as a
 * whole number of its own dots, a box off that grid has every line and letter
 * spread over two of them while the page stays sharp. So the box is measured
 * where layout put it and shifted by the missing fraction.
 *
 * The shift is written to `left` and `top`, never a transform: a transform
 * would put the box on a layer of its own, drawn from a fraction again. */

/** The shift, in the element's own pixels, that puts an edge on the nearest
 *  whole screen pixel. `laidOut` is where layout alone puts the edge, in
 *  screen pixels; `zoom` is screen pixels per pixel of the element. */
export function wholePixelShift(laidOut: number, zoom: number): number {
  // Layout keeps a length in 64ths of a pixel and cuts a finer one down to
  // the one below, so a shift a hair short of a 64th would lose all of it.
  return Math.round(((Math.round(laidOut) - laidOut) / zoom) * 64) / 64 || 0;
}

/** Where layout alone puts an edge, in screen pixels: the edge as drawn,
 *  with what the element's own transform and the shift already on it add
 *  taken back out. A transform that scales by `scale` about `origin` (from
 *  the edge, in the element's pixels) and then moves by `move` draws the edge
 *  `origin * (1 - scale) + move` further on. */
export function laidOutEdge(
  drawn: number,
  { origin, scale, move, shift, zoom }: { origin: number; scale: number; move: number; shift: number; zoom: number },
): number {
  return drawn - (origin * (1 - scale) + move + shift) * zoom;
}

interface Placement {
  left: number;
  top: number;
  zoom: number;
}

/** The element's top left corner as layout alone puts it, and its zoom. Null
 *  where there is no corner to hold: a box with no size, or one its transform
 *  turns or slants. */
function laidOut(element: HTMLElement, shift: { left: number; top: number }): Placement | null {
  const box = element.getBoundingClientRect();
  const width = element.offsetWidth;
  if (!width || !box.width) return null;
  const style = getComputedStyle(element);
  let across = { origin: 0, scale: 1, move: 0 };
  let down = { origin: 0, scale: 1, move: 0 };
  if (style.transform && style.transform !== "none" && typeof DOMMatrixReadOnly !== "undefined") {
    const matrix = new DOMMatrixReadOnly(style.transform);
    if (!matrix.is2D || matrix.b !== 0 || matrix.c !== 0 || matrix.a <= 0 || matrix.d <= 0) return null;
    const [originX = 0, originY = 0] = style.transformOrigin.split(" ").map(parseFloat);
    across = { origin: originX, scale: matrix.a, move: matrix.e };
    down = { origin: originY, scale: matrix.d, move: matrix.f };
  }
  const zoom = box.width / (width * across.scale);
  return {
    left: laidOutEdge(box.left, { ...across, shift: shift.left, zoom }),
    top: laidOutEdge(box.top, { ...down, shift: shift.top, zoom }),
    zoom,
  };
}

/** Holds a positioned element's top left corner on whole screen pixels while
 *  `on`: when it appears, when its own size changes and when the window's
 *  does. The element must take `left` and `top` (any `position` but static)
 *  and be given neither by anything else. */
export function useWholePixels(ref: RefObject<HTMLElement | null>, on: boolean): void {
  useLayoutEffect(() => {
    const element = ref.current;
    if (!on || !element) return;
    const shift = { left: 0, top: 0 };
    const place = () => {
      const at = laidOut(element, shift);
      if (!at) return;
      const left = wholePixelShift(at.left, at.zoom);
      const top = wholePixelShift(at.top, at.zoom);
      if (left === shift.left && top === shift.top) return;
      shift.left = left;
      shift.top = top;
      element.style.left = left ? `${left}px` : "";
      element.style.top = top ? `${top}px` : "";
    };
    place();
    const resized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    resized?.observe(element);
    window.addEventListener("resize", place);
    return () => {
      resized?.disconnect();
      window.removeEventListener("resize", place);
      element.style.left = "";
      element.style.top = "";
    };
  }, [ref, on]);
}
