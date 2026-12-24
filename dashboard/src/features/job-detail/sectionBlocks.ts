import type { JobDescriptionSection } from "../../api";
import { shapeBlocks } from "./descriptionShape";

/* The blocks a description section is drawn as.
 *
 * The server says what each line is, read from the employer's own markup
 * (`lines`, one kind for each non-empty line of the content). Where it gives
 * none, because the source sends plain text or the posting was read before
 * kinds were kept, the shape is read back from the words (`descriptionShape`). */

/** A list item: its lines, and the items of a list inside it. */
export type Item = { lines: string[]; items: Item[] };

export type SectionBlock =
  | { kind: "heading"; text: string }
  | { kind: "list"; items: Item[] }
  | { kind: "para"; lines: string[] };

/** What is drawn of a section: its words, and the kinds of its lines where they are known. */
export type DrawnSection = Pick<JobDescriptionSection, "key" | "title" | "content"> & Partial<Pick<JobDescriptionSection, "lines">>;

/** Sources whose fields are one requirement a line, with no mark to say so. */
const LIST_SECTIONS = new Set(["minimum_qualifications", "preferred_qualifications"]);

const TYPED_BULLET = /^(?:[•·▪◦●○■‣⁃]\s*|[-–—*]\s+)/u;

const newest = <T,>(all: T[] | null | undefined): T | undefined => all?.[all.length - 1];

const plainItem = (text: string): Item => ({ lines: [text], items: [] });

const contentLines = (content: string): string[] => content.split("\n").map((line) => line.trim()).filter(Boolean);

export function sectionBlocks(section: DrawnSection): SectionBlock[] {
  const kinds = section.lines;
  const lines = contentLines(section.content);
  // Kinds that do not fit the lines say nothing about any of them.
  if (!kinds?.length || kinds.length !== lines.length) return guessedBlocks(section, lines);

  const blocks: SectionBlock[] = [];
  lines.forEach((text, index) => {
    const last = newest(blocks);
    const list = last?.kind === "list" ? last.items : null;
    const item = newest(list);
    const above = item ? (newest(item.items) ?? item).lines : last?.kind === "para" ? last.lines : null;
    const words = text.replace(TYPED_BULLET, "");
    switch (kinds[index]) {
      case "heading":
        blocks.push({ kind: "heading", text: text.replace(/\s*[:：]$/u, "") });
        return;
      case "item":
        if (list) list.push(plainItem(words));
        else blocks.push({ kind: "list", items: [plainItem(words)] });
        return;
      case "subitem":
        if (item) item.items.push(plainItem(words));
        else blocks.push({ kind: "list", items: [plainItem(words)] });
        return;
      case "continued":
        if (above) above.push(text);
        else blocks.push({ kind: "para", lines: [text] });
        return;
      case "wrapped":
        if (above) above.push(`${above.pop() ?? ""} ${text}`.trim());
        else if (last?.kind === "heading") last.text = `${last.text} ${text}`;
        else blocks.push({ kind: "para", lines: [text] });
        return;
      default:
        blocks.push({ kind: "para", lines: [text] });
    }
  });
  // A bullet with no words after it is a mark the employer left, not an item.
  return blocks
    .map((block) => (block.kind === "list" ? { ...block, items: withWords(block.items) } : block))
    .filter((block) => block.kind !== "list" || block.items.length > 0);
}

const withWords = (items: Item[]): Item[] =>
  items
    .map((item) => ({ lines: item.lines.filter(Boolean), items: withWords(item.items) }))
    .filter((item) => item.lines.length > 0 || item.items.length > 0);

function guessedBlocks(section: DrawnSection, lines: string[]): SectionBlock[] {
  if (LIST_SECTIONS.has(section.key)) return [{ kind: "list", items: lines.map(plainItem) }];
  return shapeBlocks(section.content).map((block) =>
    block.kind === "list" ? { kind: "list", items: block.items.map(plainItem) } : block,
  );
}
