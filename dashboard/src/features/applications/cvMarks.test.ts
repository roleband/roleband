import { describe, expect, it } from "vitest";
import QUOTES from "../../../../backend/tests/fixtures/cv_quotes.json";
import { quoted, type Run } from "./cvMarks";

/** Runs one under another, each UTF-16 unit ten points wide. */
const lines = (...words: string[]): Run[] =>
  words.map((text, index) => ({ words: text, x: 0, y: 700 - index * 14, width: text.length * 10, height: 10 }));
/** A quote the engine found on page 1, looked for there. */
const on1 = (runs: Run[], text: string) => quoted(runs, { text, page: 1 }, 1);

describe("a quoted line on a CV's page", () => {
  it("covers only its own words in the run that holds them", () => {
    const [box, ...rest] = on1(lines("Led nine engineers through the move"), "nine engineers");
    expect(rest).toEqual([]);
    expect(box).toMatchObject({ x: 40, width: 140 });
  });

  it("is one box a line where it wraps, and joins the runs of one line", () => {
    const [first, second, third] = lines("Cut the posting path from", "840 ms to 210 ms", "Another line");
    const split: Run[] = [
      { ...first, words: "Cut the posting", width: 150 },
      { ...first, words: "path from", x: 160, width: 90 },
      second, third,
    ];
    const boxes = on1(split, "Cut the posting path from 840 ms to 210 ms");
    expect(boxes.map((box) => [box.y, box.x, box.width])).toEqual([[700, 0, 250], [686, 0, 160]]);
  });

  it("is found whatever its case, spacing and marks, with an accent given apart from its letter", () => {
    expect(on1(lines("• Re\u0301sume\u0301 — front‑end work"), "résumé, front-end WORK")).toHaveLength(1);
    for (const written of ["Hauptstraße 5", "HAUPTSTRAẞE 5", "Hauptstrasse 5", "HAUPTSTRASSE 5"]) {
      expect(on1(lines("Hauptstraße 5"), written), written).toHaveLength(1);
      expect(on1(lines("HAUPTSTRAẞE 5"), written), written).toHaveLength(1);
    }
  });

  it("tells letters apart by their accents, as the engine does", () => {
    expect(on1(lines("resume résumé"), "résumé")[0]).toMatchObject({ x: 70, width: 60 });
    expect(on1(lines("kiz kız"), "kız")[0].x).toBeCloseTo(40);
    expect(on1(lines("\u0131\u0301 i"), "i")[0].x).toBeCloseTo(30);
  });

  it("stands at its letters after a character of two units", () => {
    const [box] = on1(lines("𠮷田太郎"), "郎");
    expect(box.x).toBeCloseTo(40);
    expect(box.width).toBeCloseTo(10);
  });

  it("never marks a part of a number, nor another number", () => {
    const page = lines("Ran 140 closes", "Ran 4.0 million", "Ran 40 closes");
    expect(on1(page, "40 closes").map((box) => box.y)).toEqual([672]);
    expect(on1(lines("Ran 4.0 million"), "40 million")).toEqual([]);
  });

  it.each(QUOTES)("is found where the engine finds it: $quote in $held", ({ held, quote, found }) => {
    expect(quoted(lines(...held.split("\n")), { text: quote, page: null }, 1).length > 0).toBe(found);
  });

  it("marks to the foot of the page a quote that goes on overleaf", () => {
    const boxes = on1(lines("Something else", "Owned the event pipeline"), "Owned the event pipeline behind delivery estimates");
    expect(boxes.map((box) => box.y)).toEqual([686]);
  });

  it("is marked on the page the engine found it on, and on no other that ends or reads alike", () => {
    const quote = { text: "Owned the event pipeline behind delivery estimates", page: 2 };
    expect(quoted(lines("Owned the event pipeline"), quote, 1)).toEqual([]);
    expect(quoted(lines(quote.text), quote, 1)).toEqual([]);
    expect(quoted(lines(quote.text), quote, 2)).toHaveLength(1);
  });

  it("with no page known, is marked only where the whole of it stands", () => {
    const quote = { text: "Owned the event pipeline behind delivery estimates", page: null };
    expect(quoted(lines("Owned the event pipeline"), quote, 1)).toEqual([]);
    expect(quoted(lines(quote.text), quote, 1)).toHaveLength(1);
  });

  it("marks nothing for words that are not there, a few letters in common, or no words", () => {
    const page = lines("Led nine engineers", "Built the renderer");
    expect(on1(page, "Led ten engineers")).toEqual([]);
    expect(on1(page, "renderers of maps and tiles")).toEqual([]);
    expect(on1(page, "· ,")).toEqual([]);
  });
});
