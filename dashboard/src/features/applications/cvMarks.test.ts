import { describe, expect, it } from "vitest";
import { quoted, type Run } from "./cvMarks";

/** Runs one under another, each letter ten points wide. */
const lines = (...words: string[]): Run[] =>
  words.map((text, index) => ({ words: text, x: 0, y: 700 - index * 14, width: text.length * 10, height: 10 }));

describe("a quoted line on a CV's page", () => {
  it("covers only its own words in the run that holds them", () => {
    const [box, ...rest] = quoted(lines("Led nine engineers through the move"), "nine engineers");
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
    const boxes = quoted(split, "Cut the posting path from 840 ms to 210 ms");
    expect(boxes.map((box) => [box.y, box.x, box.width])).toEqual([[700, 0, 250], [686, 0, 160]]);
  });

  it("is found whatever its case, spacing, marks and accents, as the engine finds it", () => {
    expect(quoted(lines("• Résumé — front‑end work"), "resume, front-end WORK")).toHaveLength(1);
  });

  it("marks to the foot of the page a quote that goes on overleaf", () => {
    const boxes = quoted(lines("Something else", "Owned the event pipeline"), "Owned the event pipeline behind delivery estimates");
    expect(boxes.map((box) => box.y)).toEqual([686]);
  });

  it("marks nothing for words that are not there, a few letters in common, or no words", () => {
    const page = lines("Led nine engineers", "Built the renderer");
    expect(quoted(page, "Led ten engineers")).toEqual([]);
    expect(quoted(page, "renderers of maps and tiles")).toEqual([]);
    expect(quoted(page, "· ,")).toEqual([]);
  });
});
