import sheet from "./light-small.json";

/* The small light's sheet as steps to draw one after another. Places are whole pixels, one square of
 * his drawing each: where his middle is, and the floor he stands on. The frames and how long each
 * stays come from `brand/small_light.py`. */

export const FRAME = { ...sheet.frame, middle: sheet.stands.column, ground: sheet.stands.row };

export interface Place {
  x: number;
  y: number;
}
export interface SmallStep extends Place {
  frame: number;
  ms: number;
}
type SmallClip = keyof typeof sheet.clips;

export const clip = (name: SmallClip, { x, y }: Place): SmallStep[] => sheet.clips[name].frames.map(([frame, ms]) => ({ frame, ms, x, y }));
export const still = (name: SmallClip, { x, y }: Place, ms = 0): SmallStep => ({ frame: sheet.clips[name].still, ms, x, y });

/** The frame of a walk that way, `n` steps into it: two steps to a frame, so his feet do not slide. */
export function footstep(way: number, n: number): { frame: number; ms: number } {
  const feet = sheet.clips[way < 0 ? "walk-left" : "walk-right"].frames;
  const [frame, ms] = feet[Math.floor(n / 2) % feet.length];
  return { frame, ms: ms / 2 };
}

/** Puts a step on his figure, or takes him off it. */
export function drawSmallLight(figure: HTMLElement | null, step: SmallStep | null): void {
  if (!figure) return;
  figure.hidden = step === null;
  if (!step) return;
  figure.style.setProperty("--light-frame", String(step.frame));
  figure.style.transform = `translate(${step.x - FRAME.middle}px, ${step.y - FRAME.ground}px)`;
}
