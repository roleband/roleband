import sheet from "../../ui/light-small.json";

/* The small light's moves, as steps to draw one after another. Places are in the window's pixels: his
 * middle, and the floor he stands on. One square of his drawing is one pixel, and he moves by whole
 * ones. The frames and how long each stays come from `brand/small_light.py`. */

export const FRAME = { ...sheet.frame, middle: sheet.stands.column, ground: sheet.stands.row };

export interface Place {
  x: number;
  y: number;
}
export interface Step extends Place {
  frame: number;
  ms: number;
  /** In the air between his corner and the bar, where the bar's free room does not hold him. */
  loose?: true;
}
/** Where his middle may be: between the page's title and the bar's controls, on the bar's floor. */
export interface Room {
  left: number;
  right: number;
  floor: number;
}

type ClipName = keyof typeof sheet.clips;

/** How far his light and his lantern reach from his middle, on each side. */
export const REACH = { left: FRAME.middle, right: FRAME.width - FRAME.middle };
/** Out of sight over the window's edge, whatever pose he is in. */
const ABOVE = -12;

export const clip = (name: ClipName, { x, y }: Place): Step[] => sheet.clips[name].frames.map(([frame, ms]) => ({ frame, ms, x, y }));
export const still = (name: ClipName, { x, y }: Place, ms = 0): Step => ({ frame: sheet.clips[name].still, ms, x, y });

/** A clip that goes round, for this long. */
export function rests(name: ClipName, at: Place, ms: number): Step[] {
  const round = clip(name, at);
  const steps: Step[] = [];
  for (let left = ms, n = 0; left > 0; n++) {
    const step = round[n % round.length];
    steps.push({ ...step, ms: Math.min(step.ms, left) });
    left -= step.ms;
  }
  return steps;
}

const PACE = 2;

/** He walks there, two pixels at a time. */
function walks(from: Place, to: number): Step[] {
  const way = Math.sign(to - from.x);
  const feet = sheet.clips[way < 0 ? "walk-left" : "walk-right"].frames;
  return Array.from({ length: Math.ceil(Math.abs(to - from.x) / PACE) }, (_, n) => {
    const [frame, ms] = feet[Math.floor(n / 2) % feet.length];
    const x = from.x + way * Math.min(PACE * (n + 1), Math.abs(to - from.x));
    return { frame, ms: ms / 2, x, y: from.y };
  });
}

/** He hops there: a crouch, then an arc for each hop. */
function hops(from: Place, to: number, count: number): Step[] {
  const arc = [3, 6, 7, 6, 3, 0];
  const steps: Step[] = [];
  for (let hop = 0; hop < count; hop++) {
    const start = from.x + ((to - from.x) * hop) / count;
    steps.push({ ...clip("land", from)[0], x: Math.round(start), ms: 120 });
    arc.forEach((up, n) => {
      const x = Math.round(start + ((to - from.x) / count) * ((n + 1) / arc.length));
      steps.push({ ...still(n < 3 ? "rise" : "fall", { x, y: from.y - up }), ms: 60 });
    });
  }
  return [...steps, ...clip("land", { x: to, y: from.y })];
}

/** Up out of the window's top edge, so on his way he passes over nothing the bar says. */
function leaves(from: Place): Step[] {
  const steps = clip("crouch", from).map((step): Step => ({ ...step, loose: true }));
  for (let y = from.y, speed = 13; y > ABOVE; speed = Math.max(speed - 1, 5)) {
    y -= speed;
    steps.push({ ...still("rise", { x: from.x, y }, 50), loose: true });
  }
  return [...steps, { ...still("rise", { x: from.x, y: ABOVE - FRAME.height }, 260), loose: true }];
}

/** And down again somewhere else. In his corner he lands outside the bar's room. */
function arrives(to: Place, home: boolean): Step[] {
  const steps: Step[] = [];
  for (let y = ABOVE, speed = 4; y < to.y; speed += 2) {
    y = Math.min(y + speed, to.y);
    steps.push({ ...still("fall", { x: to.x, y }, 50), loose: true });
  }
  const lands = clip("land", to);
  return [...steps, ...(home ? lands.map((step): Step => ({ ...step, loose: true })) : lands)];
}

export const jumpsIn = (corner: Place, to: Place): Step[] => [...leaves(corner), ...arrives(to, false)];
export const jumpsHome = (from: Place, corner: Place): Step[] => [...leaves(from), ...arrives(corner, true)];

/** A number from `low` to `high`, whole. */
const between = (low: number, high: number, random: () => number) => Math.round(low + random() * (high - low));

export type Act = "stroll" | "hops" | "greets" | "swings" | "looks" | "sneezes" | "visits" | "trips";
export const ACTS: readonly Act[] = ["stroll", "hops", "greets", "swings", "looks", "sneezes", "visits", "trips"];

/** One thing he does, from where he stands. It ends with him on the floor, inside the room. */
export function act(name: Act, at: Place, room: Room, random: () => number): Step[] {
  const inside = (x: number) => Math.round(Math.max(room.left, Math.min(room.right, x)));
  // Away from the nearer end, so a walk is never two steps into a wall.
  const way = at.x - room.left < room.right - at.x ? 1 : -1;
  switch (name) {
    case "stroll": return walks(at, inside(at.x + way * between(40, 180, random)));
    case "hops": {
      const count = between(2, 4, random);
      return hops(at, inside(at.x + way * count * 18), count);
    }
    case "greets": return clip("greet", at);
    case "swings": return clip("swing", at);
    case "looks": return clip("look", at);
    case "sneezes": return clip("sneeze", at);
    // To the end of his room, where he lifts the lantern to what stands there.
    case "visits": {
      const end = inside(way > 0 ? Math.min(room.right, at.x + 260) : Math.max(room.left, at.x - 260));
      return [...walks(at, end), ...clip("greet", { x: end, y: at.y })];
    }
    // Too fast: he goes down flat, looks whether anyone saw it, and is glad anyway.
    case "trips": {
      const to = inside(at.x + way * 60);
      const runs = walks(at, to).map((step) => ({ ...step, ms: 45 }));
      const there = { x: to, y: at.y };
      return [...runs, { ...clip("land", there)[0], ms: 520 }, ...clip("look", there), ...clip("greet", there)];
    }
  }
}
