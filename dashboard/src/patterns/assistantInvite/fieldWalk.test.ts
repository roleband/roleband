import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import sheet from "../../ui/light-small.json";
import type { Place, SmallStep } from "../../ui/smallLight";
import { FieldWalk, LANTERN, type FieldWorld } from "./fieldWalk";

const { clips } = sheet;
const framesOf = (name: keyof typeof clips) => clips[name].frames.map(([frame]) => frame);
const READS: FieldWorld = { mood: "reads", lantern: { x: 100, y: 50 }, good: 0, still: false };

function onAField(first: FieldWorld) {
  const seen: SmallStep[] = [];
  const found: Place[] = [];
  let burns = true;
  const walk = new FieldWalk((step, lit) => {
    seen.push(step);
    burns = lit;
  }, (lantern) => found.push(lantern));
  walk.set(first);
  const last = () => seen[seen.length - 1];
  return {
    walk, seen, found, last,
    lantern: () => ({ x: last().x + LANTERN.x, y: last().y + LANTERN.y }),
    burns: () => burns,
    pass: (ms: number) => void vi.advanceTimersByTime(ms),
  };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("the light on a field of dots", () => {
  it("is where the reading is before the next answer comes, however far that is", () => {
    const field = onAField(READS);
    expect(field.lantern()).toEqual(READS.lantern);
    // The state is read every three seconds.
    for (const lantern of [{ x: 118, y: 50 }, { x: 5, y: 66 }, { x: 340, y: 131 }]) {
      field.walk.set({ ...READS, lantern });
      field.pass(2_900);
      expect(field.lantern()).toEqual(lantern);
    }
    expect(field.seen.every((step) => Number.isInteger(step.x) && Number.isInteger(step.y))).toBe(true);
  });

  it("stops, with nothing left to run, when nothing more is read", () => {
    const field = onAField(READS);
    field.pass(10_000);
    expect(field.last().frame).toBe(clips.look.still);
    expect(vi.getTimerCount()).toBe(0);
    field.walk.set({ ...READS });
    expect(vi.getTimerCount(), "the same answer moves nothing").toBe(0);
  });

  it("is glad of a pick once he is there, and says where", () => {
    const field = onAField(READS);
    const lantern = { x: 190, y: 66 };
    field.walk.set({ ...READS, lantern, good: 2 });
    field.pass(300);
    expect(field.found, "still on his way").toEqual([]);
    field.pass(2_700);
    expect(field.found).toEqual([lantern]);
    field.pass(10_000);
    expect(field.seen.map((step) => step.frame)).toEqual(expect.arrayContaining(framesOf("greet")));
    expect(field.found, "once").toHaveLength(1);
  });

  it("is not glad of a count that only changed its meaning", () => {
    const field = onAField({ ...READS, mood: "asks", good: 0.6 });
    field.pass(5_000);
    field.walk.set({ ...READS, good: 3 });
    field.pass(5_000);
    expect(field.found).toEqual([]);
  });

  it("lies down when the chat goes quiet, his lantern out, and wakes when it goes on", () => {
    const field = onAField(READS);
    field.walk.set({ ...READS, mood: "sleeps" });
    field.pass(60_000);
    expect(field.last().frame).toBe(clips.asleep.still);
    expect(field.burns()).toBe(false);
    expect(vi.getTimerCount()).toBe(0);
    const from = field.seen.length;
    field.walk.set(READS);
    field.pass(10_000);
    expect(field.seen.slice(from, from + clips.wake.frames.length).map((step) => step.frame)).toEqual(framesOf("wake"));
    expect(field.burns()).toBe(true);
  });

  it("greets a page nothing has begun on, and goes where he is led", () => {
    const field = onAField({ ...READS, mood: "waits" });
    field.pass(5_000);
    expect(field.seen.slice(0, clips.greet.frames.length).map((step) => step.frame)).toEqual(framesOf("greet"));
    // Many moves of the pointer, each with a new place, before he has reached the last.
    for (let x = 100; x <= 300; x += 10) {
      field.walk.set({ ...READS, mood: "waits", lantern: { x, y: 20 } });
      field.pass(16);
    }
    field.pass(6_000);
    expect(field.lantern()).toEqual({ x: 300, y: 20 });
  });

  it("keeps his own pace however fast the pointer moves", () => {
    const field = onAField({ ...READS, mood: "waits", lantern: { x: 0, y: 0 } });
    field.pass(5_000);
    const drawn = field.seen.length;
    for (let n = 0; n < 50; n++) {
      field.walk.set({ ...READS, mood: "waits", lantern: { x: 300 + (n % 2), y: 60 } });
      field.pass(10);
    }
    // Half a second at a step in 45 ms, and the one that set him off.
    expect(field.seen.length - drawn).toBeLessThanOrEqual(13);
    expect(field.lantern().x).toBeGreaterThan(30);
  });

  it("is one picture in his place when nothing may move", () => {
    const field = onAField({ ...READS, still: true });
    field.walk.set({ ...READS, lantern: { x: 300, y: 3 }, good: 1, still: true });
    expect(field.lantern()).toEqual({ x: 300, y: 3 });
    expect(field.found).toEqual([]);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("stands still in a hidden tab and goes on after it", () => {
    const field = onAField(READS);
    field.walk.hide(true);
    field.walk.set({ ...READS, lantern: { x: 200, y: 50 } });
    const drawn = field.seen.length;
    field.pass(60_000);
    expect(field.seen).toHaveLength(drawn);
    field.walk.hide(false);
    field.pass(3_000);
    expect(field.lantern()).toEqual({ x: 200, y: 50 });
  });
});
