import { ACTS, act, clip, jumpsHome, jumpsIn, rests, still, type Act, type Place, type Room, type Step } from "./moves";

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
  private left = 0;
  /** Whether he waits out a rest at home, rather than being about to leave. */
  private resting = false;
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
    if (asked) this.begun = true;
    if (!this.begun && world.still && world.room) {
      // A page opens and the person's choice is read: he is standing there, and does not jump in.
      this.begun = true;
      this.steps = [still("calm", landing(world.room), 100)];
      return this.next(0);
    }
    if (!before) return this.next(this.span(this.waits.first));
    const moved = !world.room !== !before.room || world.room?.floor !== before.room?.floor;
    if (!asked && !moved && world.mood === before.mood && world.still === before.still) {
      if (this.at) this.show(this.at);
      return;
    }
    if (asked || world.mood !== before.mood) this.resting = false;
    // A jump under way ends where it lands; the rest is planned again.
    const landed = this.steps.findIndex((step) => !step.loose);
    this.steps = this.at?.loose ? this.steps.slice(0, landed < 0 ? undefined : landed + 1) : [];
    this.play(asked ? 0 : this.atHome());
  }

  /** Holds him as he is, for each reason until it ends. */
  hold(reason: string, on: boolean): void {
    if (on) this.paused.add(reason);
    else this.paused.delete(reason);
    clearTimeout(this.timer);
    if (this.paused.size === 0 && this.world) this.play(this.atHome());
  }

  /** He is touched: a hop on the spot, when he is awake and at play. */
  touch(): void {
    const { world, at } = this;
    if (!world?.room || !at || at.loose || world.still || this.asleep || world.mood === "needs" || this.paused.size > 0) return;
    this.steps = act("hops", at, { left: at.x, right: at.x, floor: at.y }, () => 0);
    this.play(0);
  }

  /** Gone at once, as when something covers the bar. */
  stop(): void {
    clearTimeout(this.timer);
    this.world = null;
    this.steps = [];
    this.at = null;
    this.asleep = false;
    this.draw(null);
  }

  /** How long he stays in his corner from now. */
  private atHome = () => this.span(this.resting ? this.waits.home : this.waits.first);

  private span([low, high]: Span): number {
    return low + this.random() * (high - low);
  }

  private play(wait: number): void {
    clearTimeout(this.timer);
    if (this.paused.size > 0) return;
    if (this.steps.length > 0 || this.at) this.step();
    else this.next(wait);
  }

  private step = (): void => {
    if (this.paused.size > 0) return;
    if (this.steps.length === 0) this.steps = this.plan();
    const step = this.steps.shift();
    if (!step) {
      this.at = null;
      this.draw(null);
      return this.next(this.atHome());
    }
    this.show(step);
    // A step with no end stays until the world changes.
    if (step.ms > 0) this.timer = setTimeout(this.step, step.ms);
  };

  private show(step: Step): void {
    const room = this.world?.room;
    // The room may have shrunk under a plan made in a wider one: he never stands on a word.
    this.at = step.loose || !room ? step : { ...step, x: Math.max(room.left, Math.min(room.right, step.x)) };
    this.draw(this.at);
  }

  /** From his corner: the wait, then the jump. */
  private next(wait: number): void {
    clearTimeout(this.timer);
    const { world } = this;
    if (this.steps.length > 0) return this.step();
    if (!world?.room || this.paused.size > 0) return;
    this.timer = setTimeout(() => {
      if (!this.world?.room) return;
      this.resting = false;
      this.begun = true;
      this.left = Math.round(this.span(this.waits.acts));
      this.steps = jumpsIn(this.world.corner, landing(this.world.room));
      this.step();
    }, wait);
  }

  /** What comes next, from where he stands. Nothing: he is home. */
  private plan(): Step[] {
    const { world, at } = this;
    if (!world || !at) return [];
    if (at.x === world.corner.x && at.y === world.corner.y) return [];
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
      this.resting = true;
      return jumpsHome(here, world.corner);
    }
    this.left -= 1;
    const choice = ACTS.filter((name) => name !== this.last);
    this.last = choice[Math.min(choice.length - 1, Math.floor(this.random() * choice.length))];
    return [...rests("calm", here, this.span(this.waits.quiet)), ...act(this.last, here, world.room, this.random)];
  }
}
