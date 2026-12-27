import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../test/reducedMotion";
import { EmptyState } from "./EmptyState";
import sheet from "./light.json";
import { GREETS, still, type LightScene } from "./lightScenes";

const frame = () => Number(document.querySelector<HTMLElement>(".ui-light-figure")!.style.getPropertyValue("--light-frame"));

/* The variant split exists because the primitive's page furniture (the light
 * with his lantern, a dashed frame, a centred `--app-type-name` heading) is sized for a
 * screen's whole content column. An empty can sit INSIDE a furnished
 * container (a register body under its own column head, a 260px selector
 * rail), where that card is a regression rather than a fix. */
describe("EmptyState", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("gives the page variant the light, and hides him from assistive tech", () => {
    const { container } = render(<EmptyState title="No saved roles yet" />);

    expect(screen.getByText("No saved roles yet")).toBeInTheDocument();
    expect(container.querySelector(".empty-art .ui-light")).toHaveAttribute("aria-hidden", "true");
  });

  /* Reduced motion shows the one picture each scene stands for, so what he does is read at once. */
  it("holds the lantern up while the way out is pointed at or focused, and not over the words", async () => {
    setReducedMotion(true);
    const user = userEvent.setup();
    render(<EmptyState title="No saved roles yet" light={GREETS} actions={<a href="/">Open the Radar</a>} />);
    const { calm, point } = sheet.clips;
    expect(frame()).toBe(calm.still);

    await user.hover(screen.getByRole("link"));
    expect(frame()).toBe(point.still);
    await user.hover(screen.getByText("No saved roles yet"));
    expect(frame()).toBe(calm.still);

    await user.tab();
    expect(screen.getByRole("link")).toHaveFocus();
    expect(frame()).toBe(point.still);
    await user.tab();
    expect(frame()).toBe(calm.still);
  });

  const sleeps: LightScene = (column) => ({ opening: [], rest: [still("asleep", column)], still: still("asleep", column) });

  it("keeps the lantern up until the way out is neither pointed at nor focused", async () => {
    setReducedMotion(true);
    const user = userEvent.setup();
    render(<EmptyState title="No saved roles yet" light={GREETS} actions={<a href="/">Open the Radar</a>} />);
    const { calm, point } = sheet.clips;
    await user.tab();
    await user.hover(screen.getByRole("link"));
    await user.unhover(document.querySelector(".empty")!);
    expect(frame(), "the pointer left, and the link is still focused").toBe(point.still);
    await user.hover(screen.getByRole("link"));
    await user.tab();
    expect(frame(), "the focus left, and the link is still pointed at").toBe(point.still);
    await user.unhover(document.querySelector(".empty")!);
    expect(frame()).toBe(calm.still);
  });

  it("does not wake him with a hand he held out before he fell asleep", async () => {
    setReducedMotion(true);
    const user = userEvent.setup();
    const page = (light: LightScene) => <EmptyState title="The board" light={light} actions={<a href="/">Finish setup</a>} />;
    const { rerender } = render(page(GREETS));
    await user.tab();
    expect(frame()).toBe(sheet.clips.point.still);
    rerender(page(sleeps));
    expect(frame()).toBe(sheet.clips.asleep.still);
    await user.tab();
    expect(frame()).toBe(sheet.clips.asleep.still);
  });

  it("lets him sleep when a link is pointed at", async () => {
    setReducedMotion(true);
    render(<EmptyState title="On hold" light={sleeps} actions={<a href="/">Finish setup</a>} />);
    await userEvent.setup().hover(screen.getByRole("link"));
    expect(frame()).toBe(sheet.clips.asleep.still);
  });

  it("drops the motif and the frame for the inline variant", () => {
    const { container } = render(<EmptyState variant="inline" title="Nothing needs review." />);

    expect(screen.getByText("Nothing needs review.")).toBeInTheDocument();
    expect(container.querySelector(".empty-art")).toBeNull();
    expect(container.querySelector(".empty")).toBeNull();
    expect(container.querySelector(".ui-empty-inline")).not.toBeNull();
  });

  it("renders the way out in every variant — an empty state without one is the bug", () => {
    for (const variant of ["page", "inline", "preview"] as const) {
      const { unmount } = render(
        <EmptyState variant={variant} title="Nothing here">
          <button type="button">Show all companies</button>
        </EmptyState>,
      );
      expect(screen.getByRole("button", { name: "Show all companies" })).toBeInTheDocument();
      unmount();
    }
  });

  it("omits the body entirely when there is nothing to say", () => {
    const { container } = render(<EmptyState variant="inline" title="Nothing here" />);
    expect(container.querySelector(".ui-empty-inline-body")).toBeNull();
  });

  describe("preview", () => {
    it("draws a chart ghost that assistive tech skips and that carries no readable value", () => {
      const { container } = render(
        <EmptyState
          variant="preview"
          title="No stock prices yet"
          actions={<a href="/settings/plugins">Add your key</a>}
        >
          Stock prices come from the price feed.
        </EmptyState>,
      );

      const ghost = container.querySelector(".ui-empty-ghost-chart");
      expect(ghost).toHaveAttribute("aria-hidden", "true");
      // A picture of a chart, never its numbers: no axis label or price is text.
      expect(ghost?.textContent).toBe("");
      expect(ghost?.querySelector("text")).toBeNull();
      expect(container.querySelector(".ui-empty-ghost-rows")).toBeNull();
      // The copy and the way out stay outside the hidden ghost.
      expect(screen.getByText("No stock prices yet")).toBeVisible();
      expect(screen.getByRole("link", { name: "Add your key" })).toHaveAttribute("href", "/settings/plugins");
      expect(ghost?.contains(screen.getByRole("link", { name: "Add your key" }))).toBe(false);
    });

    it("gives each chart ghost on a page its own fill, so neither borrows the other's gradient", () => {
      const { container } = render(
        <>
          <EmptyState variant="preview" title="No pay-transparency history yet." />
          <EmptyState variant="preview" title="No posted base salary range recorded yet." />
        </>,
      );

      const gradients = [...container.querySelectorAll(".ui-empty-ghost-chart linearGradient")];
      expect(gradients).toHaveLength(2);
      const ids = gradients.map((gradient) => gradient.id);
      expect(new Set(ids).size).toBe(2);
      container.querySelectorAll(".ui-empty-ghost-chart").forEach((ghost, index) => {
        expect(ghost.querySelector("path[fill]")).toHaveAttribute("fill", `url(#${ids[index]})`);
      });
    });

    it("draws table rows instead of a chart for the rows art", () => {
      const { container } = render(<EmptyState variant="preview" art="rows" title="No comp bands yet" />);

      expect(container.querySelector(".ui-empty-ghost-rows")).toHaveAttribute("aria-hidden", "true");
      expect(container.querySelector(".ui-empty-ghost-chart")).toBeNull();
    });
  });
});
