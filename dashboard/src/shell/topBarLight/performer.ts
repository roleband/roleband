import { clip, still, type Place } from "../../ui/smallLight";
import { ACTS, act, jumpsHome, jumpsIn, rests, type Act, type Room, type Step } from "./moves";

/* What the light does in the top bar, and when. Mostly he stands there: a thing now and then with a
 * long quiet after it, never the same one twice in a row, and after a few he goes home for a while.
 * What the scan does comes before play. It knows nothing of React or the page: it is told where his
 * corner and his room are, and says what to draw. */

/** What the scan says of him: nothing, that it runs, that it waits, or that it needs the person. */
export type Mood = "free" | "works" | "waits" | "needs";

export interface World {
  /** Where he stands as the still icon. */
  corner: Place;
  /** The free part of the bar, or null when he cannot be there: he is then in his corner. */
  room: Room | null;
  mood: Mood;
  /** He stands in the bar and does nothing. */
  still: boolean;
}

type Span = readonly [number, number];
export interface Waits {
  /** From a page's opening to his first jump. */
  first: Span;
  /** The quiet between two things he does, at play and while a scan runs. */
  quiet: Span;
  works: Span;
  /** How many things he does before he goes home, and how long he stays there. */
  acts: Span;
  home: Span;
  /** How long he sleeps without a letter moving. */
  sleeps: Span;
}
export const WAITS: Waits = {
  first: [5_000, 9_000], quiet: [9_000, 24_000], works: [10_000, 20_000], acts: [5, 9], home: [240_000, 480_000], sleeps: [15_000, 30_000],
};

/** A place in the room a jump lands on, a little way in from the title. */
const landing = (room: Room): Place => ({ x: Math.min(room.left + 24, room.right), y: room.floor });

export class Performer {
  private world: World | null = null;
  private steps: Step[] = [];
  private at: Step | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private paused = new Set<string>();
  private asleep = false;
  private last: Act | null = null;
  /** How many things he still does before he goes home. */
  private left = 0;
  /** When he next leaves his corner, by the clock, so a hidden tab or a cover does not start his
   *  rest again. */
  private due = 0;
  /** Whether he has been out, or was told to be, since the page opened. */
  private begun = false;

  /** `draw` gets the step to show, or null while he is the still icon in his corner. */
  constructor(
    private readonly draw: (step: Step | null) => void,
    private readonly waits: Waits = WAITS,
    private readonly random: () => number = Math.random,
  ) {}

  /** Tells him how things stand. `asked`: the person has just chosen it, so he answers at once. */
  set(world: World, asked = false): void {
    const before = this.world;
    this.world = world;
    const now = Date.now();
    const told = asked || !before || world.still !== before.still;
    if (told) this.left = this.acts();
    if (asked) {
      this.begun = true;
      this.due = now;
    } else if (!this.begun && world.still && world.room) {
      // A page opens and the person's choice is read: he is standing there, and does not jump in.
      this.begun = true;
      this.steps = [still("calm", landing(world.room), 100)];
      return this.play();
    } else if (told || world.mood !== before.mood) {
      this.due = now + this.span(this.waits.first);
    } else if (world.room && !before.room) {
      this.due = Math.max(this.due, now + this.span(this.waits.first));
    }
    const moved = !world.room !== !before?.room || world.room?.floor !== before?.room?.floor;
    if (told || moved || world.mood !== before.mood) {
      // A jump under way ends where it lands; the rest is planned again.
      this.steps = this.at?.over ? this.steps.filter((step) => step.over) : [];
      this.play();
    } else if (this.at) this.show(this.at);
  }

  /** Holds him as he is, for each reason until it ends. */
  hold(reason: string, on: boolean): void {
    if (on) this.paused.add(reason);
    else this.paused.delete(reason);
    if (this.paused.size > 0) clearTimeout(this.timer);
    else if (this.world) this.play();
  }

  /** He is touched: a hop on the spot, when he stands there awake and at play. */
  touch(): void {
    const { world, at } = this;
    if (!world?.room || !at || at.over || at.y !== world.room.floor) return;
    if (world.still || this.asleep || world.mood === "needs" || this.paused.size > 0) return;
    this.steps = act("hops", at, { left: at.x, right: at.x, floor: at.y }, () => 0);
    this.play();
  }

  /** In his corner at once, without a jump, as when something covers the bar. */
  cut(): void {
    clearTimeout(this.timer);
    this.steps = [];
    this.at = null;
    this.asleep = false;
    this.draw(null);
  }

  /** Gone for good. */
  stop(): void {
    this.cut();
    this.world = null;
  }

  private span([low, high]: Span): number {
    return low + this.random() * (high - low);
  }

  private acts = () => Math.round(this.span(this.waits.acts));

  /** Goes on: with what he was doing, or with the wait in his corner. */
  private play(): void {
    clearTimeout(this.timer);
    if (this.paused.size > 0) return;
    if (this.steps.length > 0 || this.at) this.step();
    else if (this.world?.room) this.timer = setTimeout(this.leave, Math.max(0, this.due - Date.now()));
  }

  private leave = (): void => {
    if (!this.world?.room) return;
    this.begun = true;
    this.steps = jumpsIn(this.world.corner, landing(this.world.room));
    this.step();
  };

  private step = (): void => {
    if (this.steps.length === 0) this.steps = this.plan();
    const step = this.steps.shift();
    if (!step) {
      this.at = null;
      this.draw(null);
      return this.play();
    }
    this.show(step);
    // A step with no end stays until the world changes.
    if (step.ms > 0) this.timer = setTimeout(this.step, step.ms);
  };

  private show(step: Step): void {
    const room = this.world?.room;
    // His corner may have moved since the plan was made, and the room may have shrunk: he lands in
    // the one, and never stands on a word beside the other, nor falls across it.
    if (step.over === "corner") this.at = { ...step, x: this.world?.corner.x ?? step.x };
    else this.at = room ? { ...step, x: Math.max(room.left, Math.min(room.right, step.x)) } : step;
    this.draw(this.at);
  }

  /** What comes next, from where he stands. Nothing: he is home. */
  private plan(): Step[] {
    const { world, at } = this;
    if (!world || !at || at.over === "corner") return [];
    const wakes = this.asleep ? clip("wake", at) : [];
    if (!world.room) {
      this.asleep = false;
      return [...wakes, ...jumpsHome(at, world.corner)];
    }
    const here: Place = { x: at.x, y: world.room.floor };
    if (world.still) {
      this.asleep = false;
      if (world.mood === "free") return clip("calm", here);
      return [still({ works: "look", waits: "asleep", needs: "needs-you" }[world.mood] as "look", here)];
    }
    if (world.mood === "waits") {
      if (this.asleep) return [...rests("asleep", here, 7_200), still("asleep", here, this.span(this.waits.sleeps))];
      this.asleep = true;
      return clip("settle", here);
    }
    if (this.asleep) {
      this.asleep = false;
      return wakes;
    }
    if (world.mood === "needs") return [still("needs-you", here)];
    if (world.mood === "works") {
      const to = act("stroll", here, world.room, this.random);
      const there = { ...here, x: to[to.length - 1]?.x ?? here.x };
      return [...to, ...clip("look", there), ...rests("calm", there, this.span(this.waits.works))];
    }
    if (this.left <= 0) {
      this.left = this.acts();
      this.due = Date.now() + this.span(this.waits.home);
      return jumpsHome(here, world.corner);
    }
    this.left -= 1;
    const choice = ACTS.filter((name) => name !== this.last);
    this.last = choice[Math.min(choice.length - 1, Math.floor(this.random() * choice.length))];
    return [...rests("calm", here, this.span(this.waits.quiet)), ...act(this.last, here, world.room, this.random)];
  }
}
