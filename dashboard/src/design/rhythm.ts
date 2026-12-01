/* Rhythm literals: a bare length from 4px to 48px in a property that spaces or
 * rounds a box, written in px, rem or em (a rem or an em is read at 16px, so
 * `0.75rem` is the same literal as `12px`). Below 4px is a hairline or an
 * optical nudge; above 48px is an SVG dimension or a max-width.
 * `geometry.test.ts` holds the sheets it enrols at none, and
 * `rhythm-literals.test.ts` lets every other sheet's count only fall, both
 * through this one reading. */

const strip = (source: string) => source.replace(/\/\*[\s\S]*?\*\//g, "");

const RHYTHM_PROPS = [
  "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
  "padding-inline", "padding-block",
  "padding-inline-start", "padding-inline-end", "padding-block-start", "padding-block-end",
  "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
  "margin-inline", "margin-block",
  "margin-inline-start", "margin-inline-end", "margin-block-start", "margin-block-end",
  "gap", "row-gap", "column-gap",
  "border-radius",
  "border-top-left-radius", "border-top-right-radius",
  "border-bottom-right-radius", "border-bottom-left-radius",
];

/* A length inside one of these is not a distance the scale owns, so it is not
 * counted: in `calc()` it is a glyph or border measure taken off a token or a
 * percentage, in `clamp()` a bound on a fluid term, and in `var()` or `env()`
 * a fallback for a missing token or device inset. The lengths outside them
 * still count, so `var(--app-space-2) 12px` is one literal. A `calc()` made of
 * nothing but literal lengths takes nothing off anything, so it is read as the
 * lengths it holds. */
const EXEMPT_CALL = /^(?:var|calc|clamp|env)\(/i;
const LITERAL_CALC = /^calc\((?:[\d.\s+\-*/()]|px|rem|em)*\)$/i;
/** A zero percentage adds nothing to a length, so `calc(0% + 13px)` is 13px. */
const ZERO_PERCENT = /(?<![\w.])0(?:\.0+)?%/g;

/** The value with every exempt call, nesting included, blanked out. */
function outsideExemptCalls(value: string): string {
  let out = "";
  let i = 0;
  while (i < value.length) {
    const call = EXEMPT_CALL.exec(value.slice(i));
    if (call && !/[\w-]/.test(value[i - 1] ?? "")) {
      let depth = 0;
      let j = i + call[0].length - 1;
      for (; j < value.length; j++) {
        if (value[j] === "(") depth++;
        else if (value[j] === ")" && --depth === 0) break;
      }
      const whole = value.slice(i, j + 1);
      out += LITERAL_CALC.test(whole.replace(ZERO_PERCENT, "0")) ? ` ${whole.slice(4).replace(ZERO_PERCENT, "0")} ` : " ";
      i = j + 1;
      continue;
    }
    out += value[i++];
  }
  return out;
}

/** One entry per rhythm literal in a stylesheet's text. */
export function literalsIn(source: string): string[] {
  const out: string[] = [];
  for (const prop of RHYTHM_PROPS) {
    const re = new RegExp(`(?:^|[;{\\s])${prop}\\s*:\\s*([^;}]+)`, "gi");
    for (const match of strip(source).matchAll(re)) {
      const value = match[1];
      for (const length of outsideExemptCalls(value).matchAll(/(?<![\w.])(\d*\.?\d+)(px|rem|em)\b/gi)) {
        const n = Number(length[1]) * (length[2].toLowerCase() === "px" ? 1 : 16);
        if (n > 3 && n <= 48) out.push(`${prop}: ${value.trim()}`);
      }
    }
  }
  return out;
}
