import { describe, expect, it } from "vitest";
import RULES from "../../../../backend/tests/fixtures/pipeline_rules.json";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { owesNothing, QUIET_AFTER_DAYS } from "./board";
import { fitsOffer, OFFER_MOST } from "../../offerFigure";
import { isWebLink } from "./webLink";

/* The rules the dashboard checks before it asks, held equal to the engine's.
 * The engine's half (`test_pipeline_rules_shared.py`) reads the same file, so a
 * rule changed on one side fails here instead of turning a filled-in form into
 * a refusal on Save. */
describe("rules shared with the engine", () => {
  it("ends the same applications as owing nothing", () => {
    const stages = Object.keys(STAGE_LABEL) as StageSlug[];
    expect(stages.filter((stage) => owesNothing({ stage })).sort()).toEqual(RULES.owes_nothing);
  });

  it("calls a company quiet after the days the engine's reminder waits", () => {
    expect(QUIET_AFTER_DAYS).toEqual(RULES.quiet_after_days);
  });

  it.each(RULES.links)("takes $text as a link exactly when the engine keeps it", ({ text, ok }) => {
    expect(isWebLink(text)).toBe(ok);
  });

  it("holds each kind of offer figure to the engine's bound", () => {
    expect(OFFER_MOST).toEqual({ money: RULES.offer_most.money_below, bonus: RULES.offer_most.bonus_at_most, vesting: RULES.offer_most.vesting_at_most });
    expect(fitsOffer(RULES.offer_most.money_below - 1, "money")).toBe(true);
    expect(fitsOffer(RULES.offer_most.money_below, "money")).toBe(false);
    expect(fitsOffer(RULES.offer_most.bonus_at_most, "bonus")).toBe(true);
    expect(fitsOffer(RULES.offer_most.bonus_at_most + 0.01, "bonus")).toBe(false);
    expect(fitsOffer(RULES.offer_most.vesting_at_most + 0.01, "vesting")).toBe(false);
  });
});
