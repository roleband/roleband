import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { RadarPyramid, layerPoints, pyramidLayers } from "./RadarPyramid";
import { NO_PROGRESS } from "./walkProgress";

/* RadarPyramid draws two ways: the walk's pyramid, each layer a labelled way
   back to its step, and the funnel alone, a picture with nothing to press. */

const ALL = { accountable: true, level: true, where: true, roles: true, subjects: true };

describe("RadarPyramid's funnel option", () => {
  it("draws one layer per entry in the pyramid's own geometry, filled where its answer is saved", () => {
    const { container } = render(<RadarPyramid funnel={[true, true, false, false, false]} />);
    const svg = container.querySelector("svg.walk-pyramid-funnel")!;
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("viewBox", "0 0 192 184");
    const layers = [...svg.querySelectorAll(".walk-pyramid-funnel-layer")];
    expect(layers.map((layer) => layer.classList.contains("is-filled"))).toEqual([true, true, false, false, false]);
    expect(layers.map((layer) => layer.querySelector("polygon")!.getAttribute("points"))).toEqual(
      [0, 1, 2, 3, 4].map((index) => layerPoints(index, 5)),
    );
    // A picture only: nothing to press, no guide, share or caption.
    expect(container.querySelectorAll("[role=button], [tabindex], .walk-pyramid-guide, .walk-pyramid-caption")).toHaveLength(0);
    expect(svg).not.toHaveClass("is-small");
  });

  it("draws small inside a door, and an empty funnel stays all outline", () => {
    const { container } = render(<RadarPyramid funnel={[false, false, false]} small />);
    expect(container.querySelector("svg.walk-pyramid-funnel")).toHaveClass("is-small");
    expect(container.querySelectorAll(".walk-pyramid-funnel-layer")).toHaveLength(3);
    expect(container.querySelectorAll(".is-filled")).toHaveLength(0);
  });

  it("leaves the walk's pyramid as it was: labelled layers to press, guides and captions, no funnel", () => {
    const onGo = vi.fn();
    const layers = pyramidLayers(NO_PROGRESS, ALL, { roles: true, subjects: true }, true);
    const { container, getAllByRole } = render(<RadarPyramid layers={layers} view="level" onGo={onGo} />);
    expect(getAllByRole("button").map((layer) => layer.getAttribute("aria-label"))).toEqual(layers.map((layer) => layer.label));
    expect(container.querySelectorAll(".walk-pyramid-guide")).toHaveLength(5);
    expect(container.querySelectorAll(".walk-pyramid-caption")).toHaveLength(5);
    expect(container.querySelector(".walk-pyramid-funnel")).toBeNull();
    getAllByRole("button")[2].dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(onGo).toHaveBeenCalledWith("where");
  });
});
