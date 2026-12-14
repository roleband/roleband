import { describe, expect, it } from "vitest";
import type { JobSkill } from "../../api";
import { companyName } from "../../format";
import { fmtRange } from "../../money";
import { jobDetailFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { prepChecklist, roundChecklist } from "./roundPrep";

/* A round's preparation is built from what the radar knows of the role: the
 * skills its posting asks for most, its comp band at the posting's level and
 * place, and its company. A round keeps only the keys it ticked. */

const skill = (slug: string, importance_band: string, importance_score: number): JobSkill => ({
  concept_id: importance_score, slug, facet: "technology", category: "language", importance_band,
  importance_score, confidence: "high", modality: "required", proficiency: "unspecified", evidence: [],
});

const requirements = (skills: JobSkill[]) => ({
  state: "ready" as const, extractor_version: "1", skills, qualifications: [], required_years: null,
});

describe("a round's checklist", () => {
  it("asks for the posting's most important skills first, then the comp band, then the company", () => {
    const job = jobDetailFixture({
      requirements: requirements([
        skill("sql", "important", 60),
        skill("python", "core", 90),
        skill("excel", "supporting", 40),
        skill("kubernetes", "core", 80),
      ]),
    });

    const items = prepChecklist(job);

    expect(items.map((item) => item.key)).toEqual(["skill:python", "skill:kubernetes", "skill:sql", "pay", "company"]);
    expect(items[0].text).toBe(msg("applications-prep-skill", { skill: "Python" }));
    expect(items[3].text).toBe(msg("applications-prep-pay", { band: fmtRange(job.comp_low, job.comp_high, job.comp_median) }));
    expect(items[4]).toEqual({
      key: "company",
      text: msg("applications-prep-company", { company: companyName(job.company) }),
      to: `/company/${job.company}`,
    });
  });

  it("names five skills at most, each once, and none the posting only mentions", () => {
    const many = ["a1", "a2", "a3", "a4", "a5", "a6"].map((slug, index) => skill(slug, "core", 99 - index));
    const job = jobDetailFixture({ requirements: requirements([...many, skill("a1", "core", 70), skill("ctx", "context", 95)]) });

    const skills = prepChecklist(job).filter((item) => item.key.startsWith("skill:"));

    expect(skills.map((item) => item.key)).toEqual(["skill:a1", "skill:a2", "skill:a3", "skill:a4", "skill:a5"]);
  });

  it("leaves the comp band out when the role shows no figure, and lists the company alone for a role with no skills read", () => {
    const job = jobDetailFixture({
      comp_low: null, comp_high: null, comp_median: null, comp_base_low: null, comp_base_high: null, comp_base_median: null,
    });

    expect(prepChecklist(job).map((item) => item.key)).toEqual(["company"]);
  });

  it("marks what this round ticked, and keeps a ticked skill the posting no longer asks for, named from its slug", () => {
    const items = prepChecklist(jobDetailFixture({ requirements: requirements([skill("python", "core", 90)]) }));

    const shown = roundChecklist(items, ["company", "skill:sql", "pay"]);

    expect(shown.map((item) => [item.key, item.done])).toEqual([
      ["skill:python", false], ["pay", true], ["company", true], ["skill:sql", true],
    ]);
    expect(shown[3].text).toBe(msg("applications-prep-skill", { skill: "SQL" }));
  });
});
