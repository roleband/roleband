import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import sheet from "../../ui/light.json";
import type { FirstScan } from "./firstScan";
import { SPOTS, useScanLight } from "./scanLight";

const { clips } = sheet;
const running = (read: number): FirstScan => ({ phase: "running", count: { read, total: 150 }, back: { when: "soon" } });
const held: FirstScan = { phase: "held", count: { read: 12, total: 150 }, hold: { reason: "waiting_for_mains", until: null } };

function scanLight(first: FirstScan | null) {
  const { result, rerender } = renderHook(({ scan }) => useScanLight(scan), { initialProps: { scan: first } });
  return {
    scene: () => result.current,
    script: (column = 0) => result.current(column),
    after: (ms: number, scan: FirstScan) => {
      act(() => void vi.advanceTimersByTime(ms));
      rerender({ scan });
    },
  };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("the light during the first scan", () => {
  it("walks on when more companies are read, and stands with the lantern lit between", () => {
    const light = scanLight(running(12));
    expect(light.script().rest).toEqual([expect.objectContaining({ frame: clips.look.still, column: 0 })]);

    light.after(9_000, running(15));
    const { opening, rest } = light.script(0);
    expect(opening[0].column).toBe(Math.sign(SPOTS[0]));
    expect(rest).toEqual([expect.objectContaining({ frame: clips.look.still, column: SPOTS[0] })]);
  });

  it("does not walk while the count stands still, however long that is", () => {
    const light = scanLight(running(12));
    const before = light.scene();
    light.after(60_000, running(12));
    expect(light.scene()).toBe(before);
  });

  it("rests between walks however fast companies are read", () => {
    const light = scanLight(running(12));
    const scenes = new Set([light.scene()]);
    // A read of the status every 3 seconds for a minute, each with more companies read.
    for (let n = 1; n <= 20; n++) {
      light.after(3_000, running(12 + n));
      scenes.add(light.scene());
    }
    expect(scenes.size - 1).toBeGreaterThan(3);
    expect(scenes.size - 1).toBeLessThanOrEqual(60 / 8);
  });

  it("falls asleep when the scan is held and wakes when it goes on, but is asleep already on a board opened later", () => {
    const light = scanLight(running(12));
    light.after(0, held);
    expect(light.script().opening.map((step) => step.frame)).toEqual(clips.settle.frames.map(([frame]) => frame));
    expect(light.script().still.frame).toBe(clips.asleep.still);
    light.after(0, running(12));
    expect(light.script().opening.map((step) => step.frame)).toEqual(clips.wake.frames.map(([frame]) => frame));

    expect(scanLight(held).script().opening).toEqual([]);
  });

  it("stands still with the lantern out when the scan is stopped", () => {
    const { opening, rest } = scanLight({ phase: "stopped", count: { read: 12, total: 150 } }).script();
    expect(opening).toEqual([]);
    expect(rest).toEqual([expect.objectContaining({ frame: clips["needs-you"].still })]);
  });

  it("keeps his scene while only the words change", () => {
    const light = scanLight(held);
    const before = light.scene();
    light.after(3_000, { ...held });
    expect(light.scene()).toBe(before);
  });
});
