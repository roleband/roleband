import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setReducedMotion } from "../test/reducedMotion";
import { EChart } from "./EChart";

/* A chart draws itself in, unless the person asked for reduced motion. The
 * charting runtime is the one thing replaced: it records the options the
 * wrapper hands it. */

const drawn = vi.hoisted(() => ({ options: [] as Record<string, unknown>[] }));

vi.mock("./echartsRuntime", () => ({
  echarts: {
    init: () => ({
      setOption: (option: Record<string, unknown>) => void drawn.options.push(option),
      resize: () => undefined,
      dispose: () => undefined,
      on: () => undefined,
      off: () => undefined,
    }),
  },
}));

beforeEach(() => {
  drawn.options = [];
  // The wrapper waits for a host it can measure: jsdom has no layout.
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} unobserve() {} });
});

afterEach(() => vi.unstubAllGlobals());

async function drawChart() {
  render(<EChart ariaLabel="Postings by week" summary="Postings rose" option={{ series: [{ type: "bar", data: [1, 2] }] }} />);
  await waitFor(() => expect(drawn.options.length).toBeGreaterThan(0));
  expect(screen.getByRole("img", { name: "Postings by week" })).toBeInTheDocument();
  return drawn.options[0];
}

describe("EChart", () => {
  it("animates the series in", async () => {
    setReducedMotion(false);
    expect((await drawChart()).animation).toBe(true);
  });

  it("draws the chart still when the person asked for reduced motion", async () => {
    setReducedMotion(true);
    expect((await drawChart()).animation).toBe(false);
  });
});
