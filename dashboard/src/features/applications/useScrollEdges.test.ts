import { afterEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../../test/reducedMotion";
import { stepColumns } from "./useScrollEdges";

/* A sideways scroller moved one column at a time. */

afterEach(() => vi.unstubAllGlobals());

/** A scroller of three 200 px columns, read to the first. */
function board() {
  const node = document.createElement("div");
  for (let i = 0; i < 3; i += 1) {
    const column = document.createElement("section");
    column.className = "column";
    Object.defineProperty(column, "offsetLeft", { value: i * 200 });
    node.appendChild(column);
  }
  node.scrollTo = vi.fn() as unknown as typeof node.scrollTo;
  return node;
}

describe("stepColumns", () => {
  it("lands on the next column's edge, scrolling smoothly", () => {
    setReducedMotion(false);
    const node = board();

    stepColumns(node, 1, ".column");

    expect(node.scrollTo).toHaveBeenCalledWith({ left: 200, behavior: "smooth" });
  });

  it("lands there at once when the person asked for reduced motion", () => {
    setReducedMotion(true);
    const node = board();

    stepColumns(node, 1, ".column");

    expect(node.scrollTo).toHaveBeenCalledWith({ left: 200, behavior: "auto" });
  });
});
