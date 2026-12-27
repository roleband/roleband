import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import sheet from "../../ui/light-small.json";
import * as moves from "./moves";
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
        if (step.over === "corner") {
          expect(step.x).toBe(corner.x);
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
      expect(seen.every((step) => step && !step.over && step.y === room.floor)).toBe(true);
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
    for (let n = 0; n < 1_000 && !last()?.over; n++) pass(50);
    expect(last()?.over).toBe("corner");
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

  it("plays on when he is let out again on a page that opened with him standing still", () => {
    const { performer, seen, last, pass } = perform();
    performer.set({ ...PLAYS, still: true });
    pass(MINUTE);
    performer.set(PLAYS, true);
    seen.length = 0;
    pass(MINUTE);
    expect(seen).not.toContain(null);
    expect(last()).not.toBeNull();
    expect(new Set(seen.map((step) => step!.frame)).size, "and does things").toBeGreaterThan(3);
  });

  it("answers a choice at once, though his menu still holds him when it is made", () => {
    for (const still of [false, true]) {
      const { performer, last, pass } = perform();
      performer.set({ ...PLAYS, room: null });
      pass(10 * MINUTE);
      performer.hold("menu", true);
      performer.set({ ...PLAYS, still }, true);
      expect(last()).toBeNull();
      performer.hold("menu", false);
      pass(100);
      expect(last()).not.toBeNull();
      performer.stop();
    }
  });

  /** Plays until he is home for his rest, which is minutes long. */
  function restsAtHome() {
    const one = perform();
    one.performer.set(PLAYS);
    one.pass(10_000);
    for (let n = 0; n < 2_000 && one.last(); n++) one.pass(500);
    expect(one.last()).toBeNull();
    return one;
  }

  it("rests at home for minutes, but not when the person or the scan calls him", () => {
    const rests = restsAtHome();
    rests.pass(WAITS.home[0] - 1_000);
    expect(rests.last()).toBeNull();
    rests.seen.length = 0;
    rests.pass(WAITS.home[1] - WAITS.home[0] + 2_000);
    expect(rests.seen.some((step) => step !== null), "and then he comes out").toBe(true);
    rests.performer.stop();

    const calls: World[] = [{ ...PLAYS, still: true }, { ...PLAYS, mood: "works" }];
    for (const call of calls) {
      const { performer, last, pass } = restsAtHome();
      performer.set(call);
      pass(WAITS.first[1] + 1_000);
      expect(last()).not.toBeNull();
      performer.stop();
    }
  });

  it("rests no longer for a tab that is hidden now and then, nor for a page that covers the bar", () => {
    const hidden = restsAtHome();
    hidden.seen.length = 0;
    for (let at = 0; at < WAITS.home[1]; at += MINUTE) {
      hidden.performer.hold("hidden", true);
      hidden.pass(MINUTE / 2);
      hidden.performer.hold("hidden", false);
      hidden.pass(MINUTE / 2);
    }
    expect(hidden.seen.some((step) => step !== null), "he came out").toBe(true);
    hidden.performer.stop();

    const covered = restsAtHome();
    covered.performer.cut();
    covered.performer.set({ ...PLAYS, room: null });
    covered.pass(1_000);
    covered.performer.set(PLAYS);
    covered.pass(MINUTE);
    expect(covered.last(), "a closed cover does not end his rest").toBeNull();
  });

  it("comes back to the floor however often he is touched", () => {
    const { performer, seen, pass } = perform();
    performer.set(PLAYS);
    pass(12_000);
    seen.length = 0;
    for (let n = 0; n < 30; n++) {
      performer.touch();
      pass(170);
    }
    const highest = Math.min(...seen.map((step) => step!.y));
    expect(highest).toBeLessThan(room.floor);
    expect(room.floor - highest).toBeLessThanOrEqual(8);
  });

  it("is not touched in the middle of a jump, nor while something holds him", () => {
    const { performer, seen, last, pass } = perform();
    performer.set(PLAYS);
    for (let n = 0; n < 1_000 && last()?.over !== "bar"; n++) pass(50);
    const before = last();
    performer.touch();
    expect(last()).toBe(before);
    pass(10_000);
    performer.hold("menu", true);
    seen.length = 0;
    performer.touch();
    pass(2_000);
    expect(seen).toEqual([]);
    performer.hold("menu", false);
    pass(600);
    expect(seen.every((step) => step!.y === room.floor), "nor later for a touch made then").toBe(true);
  });

  it("falls into the room as it is when he lands, not across a title that grew under him", () => {
    const { performer, seen, last, pass } = perform();
    performer.set(PLAYS);
    for (let n = 0; n < 1_000 && !last()?.over; n++) pass(50);
    const grown = { ...room, left: 300 };
    performer.set({ ...PLAYS, room: grown });
    seen.length = 0;
    pass(3_000);
    const over = seen.filter((step) => step!.over !== "corner");
    expect(over.length).toBeGreaterThan(5);
    expect(over.every((step) => step!.x >= grown.left)).toBe(true);
  });

  it("lands in his corner where it is now, when the rail widened on his way", () => {
    const { performer, seen, last, pass } = perform();
    performer.set(PLAYS);
    pass(MINUTE);
    performer.set({ ...PLAYS, room: null });
    pass(600);
    const moved = { x: 40, y: corner.y };
    performer.set({ corner: moved, room: null, mood: "free", still: false });
    pass(5_000);
    expect(last()).toBeNull();
    expect(seen.filter((step) => step?.over === "corner").slice(-3).every((step) => step!.x === moved.x)).toBe(true);
    expect(seen.filter((step) => step === null), "in one jump").toHaveLength(1);
  });
});

describe("what he does next", () => {
  it("is never the same thing twice running", () => {
    const names: string[] = [];
    const spied = vi.spyOn(moves, "act").mockImplementation((name, at) => {
      names.push(name);
      return [{ frame: 0, ms: 100, x: at.x, y: at.y }];
    });
    const { performer, pass } = perform(5);
    performer.set(PLAYS);
    pass(120 * MINUTE);
    spied.mockRestore();
    expect(names.length).toBeGreaterThan(50);
    names.slice(1).forEach((name, n) => expect(name).not.toBe(names[n]));
  });
});
