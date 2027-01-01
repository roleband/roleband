import { describe, expect, it } from "vitest";
import { sectionBlocks, type DrawnSection } from "./sectionBlocks";

const section = (content: string, lines?: DrawnSection["lines"], key = "job_description"): DrawnSection =>
  ({ key, title: "Job description", content, lines });

const item = (text: string, items: unknown[] = []) => ({ lines: [text], items });

describe("sectionBlocks", () => {
  it("draws what the server says each line is, where the words alone would mislead", () => {
    // From the words, the first three lines are one list and the last two are prose.
    const content = "What you'll do\nWe build tools for offices\nForty of them so far\n\nOwn the roadmap.\n\nShip every week.";
    expect(sectionBlocks(section(content, ["heading", "paragraph", "continued", "item", "item"]))).toEqual([
      { kind: "heading", text: "What you'll do" },
      { kind: "para", lines: ["We build tools for offices", "Forty of them so far"] },
      { kind: "list", items: [item("Own the roadmap."), item("Ship every week.")] },
    ]);
  });

  it("parts paragraphs as the source does, whatever blank lines the text kept", () => {
    expect(sectionBlocks(section("One.\nTwo.", ["paragraph", "paragraph"]))).toEqual([
      { kind: "para", lines: ["One."] },
      { kind: "para", lines: ["Two."] },
    ]);
  });

  it("nests a list inside its item and goes back out to the next one", () => {
    const content = "Experience:\n10+ years\nMatrix companies\nFrench";
    expect(sectionBlocks(section(content, ["item", "subitem", "subitem", "item"]))).toEqual([
      { kind: "list", items: [item("Experience:", [item("10+ years"), item("Matrix companies")]), item("French")] },
    ]);
  });

  it("keeps the further lines of an item in it, and joins a line the file wrapped", () => {
    const content = "Make content\nWrite docs\nand demos.\nLead";
    expect(sectionBlocks(section(content, ["item", "continued", "wrapped", "item"]))).toEqual([
      { kind: "list", items: [{ lines: ["Make content", "Write docs and demos."], items: [] }, item("Lead")] },
    ]);
    expect(sectionBlocks(section("You lead upgrades,\nand success.", ["paragraph", "wrapped"]))).toEqual([
      { kind: "para", lines: ["You lead upgrades, and success."] },
    ]);
  });

  it("drops the mark that made a line a bullet or a heading, never an employer's own", () => {
    const content = "Nice to have：\n• Go\n- Rust\n*nix";
    expect(sectionBlocks(section(content, ["heading", "item", "item", "item"]))).toEqual([
      { kind: "heading", text: "Nice to have" },
      { kind: "list", items: [item("Go"), item("Rust"), item("*nix")] },
    ]);
  });

  it("gives a bullet from a cell of its own the words beside it, and draws no empty item", () => {
    const content = "•\nOwn the roadmap\n•\nShip weekly\n•";
    expect(sectionBlocks(section(content, ["item", "wrapped", "item", "wrapped", "item"]))).toEqual([
      { kind: "list", items: [item("Own the roadmap"), item("Ship weekly")] },
    ]);
    expect(sectionBlocks(section("Lead\n•", ["paragraph", "item"]))).toEqual([{ kind: "para", lines: ["Lead"] }]);
  });

  it("reads the shape from the words where the server gives no kinds, or kinds that do not fit", () => {
    const content = "Own a portfolio\nWrite the playbook\nReport progress";
    const guessed = [{ kind: "list", items: [item("Own a portfolio"), item("Write the playbook"), item("Report progress")] }];
    expect(sectionBlocks(section(content))).toEqual(guessed);
    expect(sectionBlocks(section(content, []))).toEqual(guessed);
    expect(sectionBlocks(section(content, ["paragraph"]))).toEqual(guessed);
  });

  it("lists a field of one requirement a line only while nothing says otherwise", () => {
    const content = "10+ years in product.\nAI systems.";
    expect(sectionBlocks(section(content, undefined, "minimum_qualifications"))).toEqual([
      { kind: "list", items: [item("10+ years in product."), item("AI systems.")] },
    ]);
    expect(sectionBlocks(section(content, ["heading", "item"], "minimum_qualifications"))[0].kind).toBe("heading");
  });
});
