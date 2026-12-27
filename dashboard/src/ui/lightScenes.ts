import sheet from "./light.json";

/* What the light with his lantern does on a page, as steps to draw one after another. The frames,
 * and how long each stays, come from `brand/moving.py`; a scene says which clips follow each other
 * and where on his stage he is, in squares of the drawing. */

type ClipName = keyof typeof sheet.clips;

/** One picture of him: the frame on the sheet, how long it stays, and his column on the stage. */
export interface LightStep {
  frame: number;
  ms: number;
  column: number;
}

/** The steps that play once, then the ones he rests in: several go round, one simply stays. */
export interface LightScript {
  opening: LightStep[];
  rest: LightStep[];
  /** The one picture for a person who asked for less motion. */
  still: LightStep;
}

/** A scene is asked where he stands as it begins, so he goes on from there. Keep its identity
 *  stable: a new one plays from its start. */
export type LightScene = (column: number) => LightScript;

export function clip(name: ClipName, column: number): LightStep[] {
  return sheet.clips[name].frames.map(([frame, ms]) => ({ frame, ms, column }));
}

export function still(name: ClipName, column: number): LightStep {
  return { frame: sheet.clips[name].still, ms: 0, column };
}

/** He walks one square at a time and arrives; no steps when he is there already. */
export function walk(from: number, to: number): LightStep[] {
  const way = Math.sign(to - from);
  const feet = sheet.clips[way < 0 ? "walk-left" : "walk-right"].frames;
  // Two squares to a frame of the walk, so his feet do not slide.
  return Array.from({ length: Math.abs(to - from) }, (_, n) => {
    const [frame, ms] = feet[Math.floor(n / 2) % feet.length];
    return { frame, ms: ms / 2, column: from + way * (n + 1) };
  });
}

const calm = (opening: ClipName | null): LightScene => (column) => ({
  opening: opening === null ? [] : clip(opening, column),
  rest: clip("calm", column),
  still: still("calm", column),
});

/** He is there, and blinks now and then: a page a person may meet every day. */
export const STANDS = calm(null);
/** An empty page opens: he lifts the lantern once, glad, and lowers it. */
export const GREETS = calm("greet");
/** Filters hid everything: he looks to both sides once. */
export const LOOKS_ABOUT = calm("look");

/** The scenes that end with him awake and at rest, so he can answer a pointer. */
export const ANSWERS: ReadonlySet<LightScene> = new Set([STANDS, GREETS, LOOKS_ABOUT]);

/** The way out is pointed at: he holds the lantern up until it is not. */
export const POINTS: LightScene = (column) => ({
  opening: clip("point", column),
  rest: [still("point", column)],
  still: still("point", column),
});
/** And then he lowers it. */
export const LOWERS: LightScene = (column) => ({ ...STANDS(column), opening: clip("point", column).reverse() });
