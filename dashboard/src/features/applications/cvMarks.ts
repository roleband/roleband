/* Finding a quoted line of a CV among the words of one of its pages, by the
 * rules the engine found it with (`tracker/agents/cv_notes.py`); the cases in
 * `backend/tests/fixtures/cv_quotes.json` hold the two equal. */

/** A line of the CV, and the page the engine found it on: null when it read none. */
export interface Quote {
  text: string;
  page: number | null;
}

/** The letters and digits of a text, in one case. A number also keeps the point
 *  or comma inside it and the minus before it. */
interface Letters {
  text: string;
  /** Where something between two kept characters was left out, and each side of
   *  a minus: before a number it may be a list's dash. */
  gaps: ReadonlySet<number>;
  /** Where what was left out between two digits is a sign, so 3-5 is not 35. */
  signs: ReadonlySet<number>;
  /** For each UTF-16 unit of `text`, the part of the source it came from. */
  from: number[];
  until: number[];
}

const DIGIT = /^\p{Nd}$/u;
const LETTER = /^\p{L}$/u;
const KEPT = /^[\p{L}\p{N}]$/u;
const SIGN = /^[\p{P}\p{S}]$/u;

/** The whole character that ends, or starts, at a place in a text: some take two units. */
const charBefore = (text: string, at: number) => Array.from(text.slice(Math.max(at - 2, 0), at)).pop() ?? "";
const charAfter = (text: string, at: number) => Array.from(text.slice(at, at + 2))[0] ?? "";

/** One case for a letter, as the engine's `casefold`: up and down again makes
 *  \u00df and its capital \u1e9e the ss they are, and a dotless \u0131 is no i. */
const fold = (letter: string) => (letter === "\u0131" ? letter : letter.toLowerCase().toUpperCase().toLowerCase());

function letters(source: string): Letters {
  const read: { char: string; from: number; until: number }[] = [];
  // A letter is folded with what completes it: a PDF may give apart an accent,
  // the later parts of a Korean syllable or the voicing mark of a narrow kana.
  for (const { 0: cluster, index } of source.matchAll(/.[\p{M}\u1160-\u11ff\uff9e\uff9f]*/gsu)) {
    for (const char of Array.from(cluster.normalize("NFKC"), fold).join("")) read.push({ char, from: index, until: index + cluster.length });
  }
  let text = "";
  const gaps = new Set([0]);
  const signs = new Set<number>();
  const from: number[] = [];
  const until: number[] = [];
  read.forEach(({ char, ...at }, index) => {
    const before = read[index - 1]?.char ?? "";
    const after = read[index + 1]?.char ?? "";
    const minus = /^[-\u2212]$/.test(char) && DIGIT.test(after) && !KEPT.test(before);
    const kept = minus ? "-" : KEPT.test(char) || (/^[.,]$/.test(char) && DIGIT.test(before) && DIGIT.test(after)) ? char : "";
    if (minus || !kept) gaps.add(text.length);
    if (!kept && SIGN.test(char)) signs.add(text.length);
    text += kept;
    if (minus) gaps.add(text.length);
    for (let unit = 0; unit < kept.length; unit++) {
      from.push(at.from);
      until.push(at.until);
    }
  });
  for (const at of signs) if (!DIGIT.test(charBefore(text, at)) || !DIGIT.test(charAfter(text, at))) signs.delete(at);
  return { text, gaps, signs, from, until };
}

/** Where the quote starts on the page, -1 when it is not there. A number at
 *  either end of it is the whole number there, never a part of one, and it may
 *  start after its minus. Two numbers with a sign between them are never one
 *  number on the other side. */
function find(page: Letters, quote: Letters): number {
  const wanted = quote.text;
  const cut = (at: number, own: string, beside: string) => DIGIT.test(own) && beside !== "" && !page.gaps.has(at) && !LETTER.test(beside);
  for (let at = page.text.indexOf(wanted); at >= 0; at = page.text.indexOf(wanted, at + 1)) {
    const end = at + wanted.length;
    if (cut(at, charAfter(wanted, 0), charBefore(page.text, at)) || cut(end, charBefore(wanted, wanted.length), charAfter(page.text, end))) continue;
    const joined = [...quote.signs].some((inside) => !page.gaps.has(at + inside))
      || [...page.signs].some((sign) => sign > at && sign < end && !quote.gaps.has(sign - at));
    if (!joined) return at;
  }
  return -1;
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

const oneLine = (a: Run, b: Run) => Math.abs(a.y - b.y) < b.height / 2;

/** The parts of page `number`'s runs that a quote covers, one box for each line.
 *  A quote is marked on the page it starts on, to that page's foot when it goes
 *  on overleaf. */
export function quoted(runs: readonly Run[], quote: Quote, number: number): Run[] {
  if (quote.page != null && quote.page !== number) return [];
  const asked = letters(quote.text);
  const wanted = asked.text;
  if (!/[\p{L}\p{N}]/u.test(wanted)) return [];
  let words = "";
  const starts = runs.map((run, index) => {
    const last = runs[index - 1] as Run | undefined;
    // Two runs that touch may be one word or one number.
    if (last && !(oneLine(last, run) && run.x - (last.x + last.width) < run.height * 0.1)) words += " ";
    const start = words.length;
    words += run.words;
    return start;
  });
  const page = letters(words);
  let start = find(page, asked);
  if (start < 0 && quote.page === number) {
    // The longest start of the quote the page ends with, if it is most of a line.
    const most = Math.min(wanted.length - 1, page.text.length);
    for (let length = most; length >= 12 && start < 0; length--) {
      if (page.text.endsWith(wanted.slice(0, length))) start = page.text.length - length;
    }
  }
  if (start < 0) return [];
  const from = page.from[start];
  const until = page.until[Math.min(start + wanted.length, page.text.length) - 1];
  const found: Run[] = [];
  runs.forEach((run, index) => {
    // The letters of a run are taken as equally wide: the marks are a hand's.
    const first = Math.max(from - starts[index], 0) / run.words.length;
    const last = Math.min(until - starts[index], run.words.length) / run.words.length;
    if (first >= last) return;
    const box = { ...run, x: run.x + run.width * first, width: run.width * (last - first) };
    const line = found[found.length - 1] as Run | undefined;
    if (line && oneLine(line, box) && box.x >= line.x) line.width = box.x + box.width - line.x;
    else found.push(box);
  });
  return found;
}
