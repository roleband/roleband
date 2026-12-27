import { clip, footstep, FRAME, still, type Place, type SmallStep } from "../../ui/smallLight";

/* The light on a field of dots: where he goes, and what he does there. He is asked for a place for his
 * lantern, walks until it is there, and then rests as what goes on asks of him. He knows nothing of
 * React or the page. */

/** `waits`: nothing goes on, and he may be led about. `asks`: an assistant talks with the person.
 *  `reads`: it reads the field. `sleeps`: it has gone quiet. */
export type FieldMood = "waits" | "asks" | "reads" | "sleeps";

export interface FieldWorld {
  mood: FieldMood;
  /** Where the middle of his lantern's glass is wanted, in the field's pixels. */
  lantern: Place;
  /** How many good things have come so far: an answer saved, a pick found. More of them, and he is
   *  glad once for each look, when he has arrived. */
  good: number;
  /** One picture for what goes on, and no way there. */
  still: boolean;
}

/** From his middle and his floor to the middle of the lantern's glass while he carries it. */
export const LANTERN: Place = { x: 21, y: 18 - FRAME.ground };

/** A longer way is walked faster, so he is where the reading is before it is read again. */
const ARRIVES_IN = 24;
/** While he is led by the pointer. */
const LED = 5;
const REST = { waits: "calm", asks: "look", reads: "look", sleeps: "asleep" } as const;

export class FieldWalk {
  private world: FieldWorld | null = null;
  private at: Place = { x: 0, y: 0 };
  private steps: SmallStep[] = [];
  private timer: ReturnType<typeof setTimeout> | undefined;
  private pace = 1;
  private paces = 0;
  private asleep = false;
  private glad = false;
  /** Rounds of what he does at rest before he only stands, or lies, there. */
  private rounds = 0;
  private hidden = false;
  private walking = false;
  /** While he is glad, which he is to the end of it. */
  private cheering = false;

  /** `found` is told as he is glad of something good, with where his lantern is. */
  constructor(
    private readonly draw: (step: SmallStep, burns: boolean) => void,
    private readonly found: (lantern: Place) => void = () => {},
  ) {}

  set(world: FieldWorld): void {
    const before = this.world;
    this.world = world;
    const to = { x: Math.round(world.lantern.x) - LANTERN.x, y: Math.round(world.lantern.y) - LANTERN.y };
    if (!before || before.still || world.still) {
      this.at = to;
      this.asleep = world.mood === "sleeps";
      this.steps = [];
      this.glad = this.cheering = this.walking = false;
      if (world.still) {
        clearTimeout(this.timer);
        return this.show(still(REST[world.mood], to));
      }
      // A page met before anything goes on: he greets it.
      if (world.mood === "waits") this.steps = clip("greet", to);
      return this.step();
    }
    // Answers and picks are counted apart, so only more of the same is news.
    if (world.mood === before.mood && world.good > before.good) this.glad = true;
    if (world.mood !== before.mood) {
      this.rounds = 0;
      this.steps = [];
    }
    const far = Math.max(Math.abs(to.x - this.at.x), Math.abs(to.y - this.at.y));
    this.pace = world.mood === "waits" ? LED : Math.max(2, Math.ceil(far / ARRIVES_IN));
    // What he plays at rest gives way to a walk; gladness is played to its end.
    if (far > 0 && !this.cheering) this.steps = [];
    // On his way he keeps his own pace, however often the place is moved: his next step sees it.
    if (this.walking) return;
    if (far > 0 || this.glad || world.mood !== before.mood) this.step();
  }

  /** Stops him in a hidden tab, and lets him go on. */
  hide(hidden: boolean): void {
    this.hidden = hidden;
    clearTimeout(this.timer);
    if (!hidden && this.world && !this.world.still) this.step();
  }

  stop(): void {
    clearTimeout(this.timer);
    this.world = null;
  }

  private show(step: SmallStep): void {
    this.at = { x: step.x, y: step.y };
    this.draw(step, !this.asleep);
  }

  private step = (): void => {
    clearTimeout(this.timer);
    if (this.hidden || !this.world) return;
    this.walking = false;
    const step = this.steps.shift() ?? this.next();
    this.show(step);
    if (this.steps.length === 0) this.cheering = false;
    // A step with no end stays until something changes.
    if (step.ms > 0) this.timer = setTimeout(this.step, step.ms);
  };

  /** What he does with nothing left of a clip: wake, walk, be glad, or rest. */
  private next(): SmallStep {
    const { mood, lantern } = this.world!;
    const plays = (steps: SmallStep[]): SmallStep => {
      this.steps = steps;
      return this.steps.shift()!;
    };
    if (this.asleep && mood !== "sleeps") {
      this.asleep = false;
      return plays(clip("wake", this.at));
    }
    const dx = Math.round(lantern.x) - LANTERN.x - this.at.x;
    const dy = Math.round(lantern.y) - LANTERN.y - this.at.y;
    if (mood !== "sleeps" && (dx !== 0 || dy !== 0)) {
      this.walking = true;
      const step = footstep(dx, this.paces++);
      // Both ways end together, so he goes straight there.
      const left = Math.ceil(Math.max(Math.abs(dx), Math.abs(dy)) / this.pace);
      return { ...step, ms: step.ms * (mood === "waits" ? 0.5 : 1), x: this.at.x + Math.round(dx / left), y: this.at.y + Math.round(dy / left) };
    }
    if (this.glad && mood !== "sleeps") {
      this.glad = false;
      this.cheering = true;
      this.found({ x: this.at.x + LANTERN.x, y: this.at.y + LANTERN.y });
      return plays(clip("greet", this.at));
    }
    if (mood === "sleeps" && !this.asleep) {
      this.asleep = true;
      return plays(clip("settle", this.at));
    }
    if (mood === "waits") return plays(clip("calm", this.at));
    // He looks about once, or his letters drift a while, and then nothing moves.
    if (this.rounds++ < (mood === "sleeps" ? 3 : 1)) return plays(clip(REST[mood], this.at));
    return still(REST[mood], this.at);
  }
}
