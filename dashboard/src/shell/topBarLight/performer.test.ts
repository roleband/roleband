import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import sheet from "../../ui/light-small.json";
import type { Step } from "./moves";
import { Performer, WAITS, type World } from "./performer";

const { clips } = sheet;
const framesOf = (name: keyof typeof clips) => new Set(clips[name].frames.map(([frame]) => frame));
const corner = { x: 27, y: 57 };
const room = { left: 143, right: 600, floor: 41 };
const PLAYS: World = { corner, room, mood: "free", still: false };
const MINUTE = 60_000;

/** The same run every time, from a small generator with a seed. */
const seeded = (seed: number) => () => {
  seed = (seed * 16_807) % 2_147_483_647;
  return (seed - 1) / 2_147_483_646;
};

function perform(seed = 7) {
  const seen: (Step | null)[] = [];
  const performer = new Performer((step) => seen.push(step), WAITS, seeded(seed));
  return { performer, seen, last: () => seen[seen.length - 1] ?? null, pass: (ms: number) => void vi.advanceTimersByTime(ms) };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("the light in the top bar", () => {
  it("jumps out of his corner, stays in his room, and goes home for a rest, over an hour of play", () => {
    for (const seed of [1, 7, 42]) {
      const { performer, seen, pass } = perform(seed);
      performer.set(PLAYS);
      pass(60 * MINUTE);
      const steps = seen.filter((step) => step !== null);
      for (const step of steps) {
        if (step.loose) {
          // Between the two he rises over his corner or the room, never over the title between them.
          expect(step.x === corner.x || (step.x >= room.left && step.x <= room.right)).toBe(true);
        } else {
          expect(step.x).toBeGreaterThanOrEqual(room.left);
          expect(step.x).toBeLessThanOrEqual(room.right);
          expect(step.y).toBeLessThanOrEqual(room.floor);
        }
        expect(Number.isInteger(step.x) && Number.isInteger(step.y)).toBe(true);
      }
      expect(seen.filter((step) => step === null).length, "he went home and came out again").toBeGreaterThan(2);
      performer.stop();
    }
  });

  it("stands quiet most of the time", () => {
    const { pass } = perform();
    let moving = 0;
    let where = "";
    const watch = new Performer((step) => { where = step ? `${step.x},${step.y}` : "home"; }, WAITS, seeded(3));
    watch.set(PLAYS);
    for (let at = 0; at < 30 * MINUTE; at += 500) {
      const before = where;
      pass(500);
      if (where !== before) moving += 500;
    }
    expect(moving / (30 * MINUTE)).toBeLessThan(0.25);
    watch.stop();
  });

  it("stands still when he is asked to, at once, where he is", () => {
    const { performer, last, pass } = perform();
    performer.set(PLAYS);
    pass(2 * MINUTE);
    const at = last()!;
    performer.set({ ...PLAYS, still: true }, true);
    pass(10 * MINUTE);
    expect([last()!.x, last()!.y]).toEqual([at.x, room.floor]);
    expect(framesOf("calm")).toContain(last()!.frame);
  });

  it("is in the bar already when a page opens with him standing still, without a jump", () => {
    // The scan's state and the saved choice are each read a moment after the page draws.
    for (const before of [null, { ...PLAYS, room: null, still: true }, PLAYS]) {
      const { performer, seen, last, pass } = perform();
      if (before) performer.set(before);
      pass(500);
      performer.set({ ...PLAYS, still: true });
      pass(10);
      expect(last()).not.toBeNull();
      pass(5 * MINUTE);
      expect(seen.every((step) => step && !step.loose && step.y === room.floor)).toBe(true);
      performer.stop();
    }
  });

  it("goes back to his corner when his room is taken, and leaves it no more", () => {
    const { performer, seen, last, pass } = perform();
    performer.set(PLAYS);
    pass(2 * MINUTE);
    expect(last()).not.toBeNull();
    performer.set({ ...PLAYS, room: null });
    pass(5_000);
    expect(last()).toBeNull();
    const shown = seen.length;
    pass(60 * MINUTE);
    expect(seen).toHaveLength(shown);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("finishes a jump he has begun before he does as he is told", () => {
    const { performer, seen, last, pass } = perform();
    performer.set(PLAYS);
    while (!last()?.loose) pass(50);
    pass(400);
    performer.set({ ...PLAYS, room: null });
    pass(10_000);
    expect(last()).toBeNull();
    // From one step to the next he never leaps: only out of sight does he change place.
    const steps = seen.filter((step) => step !== null);
    steps.slice(1).forEach((step, n) => {
      if (Math.abs(step.x - steps[n].x) > 4) expect(Math.min(step.y, steps[n].y)).toBeLessThan(0);
    });
  });

  it("steps off a word at once when his room shrinks", () => {
    const { performer, last, pass } = perform();
    performer.set({ ...PLAYS, still: true });
    pass(1_000);
    performer.set({ ...PLAYS, still: true, room: { ...room, left: 300 } });
    expect(last()!.x).toBe(300);
  });

  it("lies down while scans wait, wakes when they go on, and stands still when the person is needed", () => {
    const { performer, last, pass } = perform();
    performer.set({ ...PLAYS, still: false });
    pass(MINUTE);
    performer.set({ ...PLAYS, mood: "waits" });
    pass(20_000);
    expect(framesOf("asleep")).toContain(last()!.frame);
    performer.set({ ...PLAYS, mood: "works" });
    pass(clips.wake.frames[0][1] - 10);
    expect(last()!.frame).toBe(clips.wake.frames[0][0]);
    pass(MINUTE);
    expect(framesOf("asleep")).not.toContain(last()!.frame);
    performer.set({ ...PLAYS, mood: "needs" });
    pass(5_000);
    expect(last()!.frame).toBe(clips["needs-you"].still);
    expect(vi.getTimerCount(), "nothing is left to move him").toBe(0);
  });

  it("holds as he is while his menu is open or the tab is hidden, until neither holds him", () => {
    const { performer, seen, pass } = perform();
    performer.set(PLAYS);
    pass(MINUTE);
    performer.hold("menu", true);
    performer.hold("hidden", true);
    const shown = seen.length;
    pass(10 * MINUTE);
    performer.hold("menu", false);
    pass(10 * MINUTE);
    expect(seen).toHaveLength(shown);
    performer.hold("hidden", false);
    pass(MINUTE);
    expect(seen.length).toBeGreaterThan(shown);
  });

  it("hops on the spot when he is touched, but not asleep or told to stand still", () => {
    const { performer, last, seen, pass } = perform();
    performer.set(PLAYS);
    pass(12_000);
    const at = last()!.x;
    seen.length = 0;
    performer.touch();
    pass(1_500);
    expect(seen.some((step) => step!.y < room.floor)).toBe(true);
    expect(new Set(seen.map((step) => step!.x))).toEqual(new Set([at]));

    for (const calm of [{ ...PLAYS, still: true }, { ...PLAYS, mood: "waits" as const }]) {
      performer.set(calm);
      pass(20_000);
      seen.length = 0;
      performer.touch();
      pass(1_500);
      expect(seen.every((step) => step!.y === room.floor)).toBe(true);
    }
  });
});
