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
  /** How much of the person's answers is saved. More of it while the assistant asks, and he is glad. */
  answered: number;
  /** How many picks the run has, when that is known. He is glad of each one found while he is here. */
  picks?: number;
  /** One picture for what goes on, and no way there. */
  still: boolean;
}

/** From his middle and his floor to the middle of the lantern's glass while he carries it. */
export const LANTERN: Place = { x: 21, y: 18 - FRAME.ground };

/** How far he reaches from the middle of the glass: his side, the lantern's edge as it swings on a
 *  walk, and his feet. Over him it is the first row's dot, whose middle is 3px down: only the tip of his
 *  flame is higher. */
const REACH = { left: 32, right: 6, top: 3, bottom: 21 };

/** The place nearest to the one wanted where all of him stands on the field. His light is wide enough
 *  to reach a dot at the edge from there. */
export function onField({ x, y }: Place, field: { width: number; height: number }): Place {
  return {
    x: Math.max(REACH.left, Math.min(field.width - REACH.right, x)),
    y: Math.max(REACH.top, Math.min(field.height - REACH.bottom, y)),
  };
}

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
  /** An answer was saved, and he has not shown it yet. */
  private glad = false;
  /** The picks last heard of, and those of them he has not been glad of yet. */
  private picks: number | null = null;
  private owed = 0;
  /** Rounds of what he does at rest before he only stands, or lies, there. */
  private rounds = 0;
  private hidden = false;
  private walking = false;
  /** While he is glad, which he is to the end of it. */
  private cheering = false;

  /** `found` is told as he is glad of a pick, once for each, with where his lantern is. */
  constructor(
    private readonly draw: (step: SmallStep, burns: boolean) => void,
    private readonly found: (lantern: Place) => void = () => {},
  ) {}

  set(world: FieldWorld): void {
    const before = this.world;
    this.world = world;
    let news = this.hear(world.picks);
    const to = { x: Math.round(world.lantern.x) - LANTERN.x, y: Math.round(world.lantern.y) - LANTERN.y };
    if (!before || before.still || world.still) {
      this.at = to;
      this.asleep = world.mood === "sleeps";
      this.steps = [];
      this.glad = this.cheering = this.walking = false;
      this.owed = 0;
      if (world.still) {
        clearTimeout(this.timer);
        return this.show(still(REST[world.mood], to));
      }
      // A page met before anything goes on: he greets it.
      if (world.mood === "waits") this.steps = clip("greet", to);
      return this.step();
    }
    if (world.mood !== before.mood) {
      news = true;
      this.rounds = 0;
      this.glad = this.cheering = false;
    }
    // Also when the answer is what brought the chat back.
    if (world.mood === "asks" && world.answered > before.answered) news = this.glad = true;
    const far = Math.max(Math.abs(to.x - this.at.x), Math.abs(to.y - this.at.y));
    this.pace = world.mood === "waits" ? LED : Math.max(2, Math.ceil(far / ARRIVES_IN));
    // On his way he keeps his own pace, however often the place is moved, and gladness is played to its
    // end: the step after sees what is new.
    if (this.walking || this.cheering) return;
    if (far === 0 && !news) return;
    // What he plays at rest gives way.
    this.steps = [];
    this.step();
  }

  /** Whether there are new picks. Those there were before he came are none, and fewer than before are
   *  another run's. */
  private hear(picks: number | undefined): boolean {
    const before = this.picks;
    if (picks === undefined || picks === before) return false;
    this.picks = picks;
    if (before === null) return false;
    this.owed = picks < before ? picks : this.owed + picks - before;
    return this.owed > 0;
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
    if (mood !== "sleeps" && (this.glad || this.owed > 0)) {
      this.glad = false;
      this.cheering = true;
      if (this.owed > 0) {
        this.owed--;
        this.found({ x: this.at.x + LANTERN.x, y: this.at.y + LANTERN.y });
      }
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
