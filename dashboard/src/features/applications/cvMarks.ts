/* Finding a quoted line of a CV among the words of one of its pages. */

/** The letters and digits of a text, without case or accents, as the engine
 *  compares a quote, and for each the character it came from. */
function letters(text: string): { text: string; from: number[] } {
  const kept: string[] = [];
  const from: number[] = [];
  let at = 0;
  for (const char of text) {
    for (const part of char.normalize("NFKD").toLowerCase()) {
      if (/[\p{L}\p{N}]/u.test(part)) {
        kept.push(part);
        from.push(at);
      }
    }
    at += char.length;
  }
  return { text: kept.join(""), from };
}

/** A run of words as the PDF places it. */
export interface Run {
  words: string;
  /** The run's box, from its left foot, in the page's points. */
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The parts of a page's runs that a quote covers, one box for each line. A
 *  quote that ends on the next page is marked to this page's foot. */
export function quoted(runs: readonly Run[], quote: string): Run[] {
  const wanted = letters(quote).text;
  if (!wanted) return [];
  const spread = runs.map((run) => letters(run.words));
  const page = spread.map((run) => run.text).join("");
  let start = page.indexOf(wanted);
  if (start < 0) {
    // The longest start of the quote the page ends with, if it is most of a line.
    const most = Math.min(wanted.length - 1, page.length);
    for (let length = most; length >= 12 && start < 0; length--) {
      if (page.endsWith(wanted.slice(0, length))) start = page.length - length;
    }
  }
  if (start < 0) return [];
  const end = Math.min(start + wanted.length, page.length);
  const found: Run[] = [];
  let offset = 0;
  runs.forEach((run, index) => {
    const held = spread[index];
    const first = Math.max(start - offset, 0);
    const last = Math.min(end - offset, held.text.length) - 1;
    offset += held.text.length;
    if (first > last) return;
    // The letters of a run are taken as equally wide: the marks are a hand's.
    const from = first === 0 ? 0 : held.from[first] / run.words.length;
    const to = last === held.text.length - 1 ? 1 : (held.from[last] + 1) / run.words.length;
    const box = { ...run, x: run.x + run.width * from, width: run.width * (to - from) };
    const line = found[found.length - 1] as Run | undefined;
    if (line && Math.abs(line.y - box.y) < box.height / 2 && box.x >= line.x) line.width = box.x + box.width - line.x;
    else found.push(box);
  });
  return found;
}
