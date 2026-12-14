import { describe, expect, it } from "vitest";
import { msg } from "../../test/msg";
import { interviewEnds, interviewOutline, interviewPast, interviewWhen, isDated, notesToKeep, notesToStartFrom } from "./interviewWords";

/* A round is over when it has begun, and an all-day one when its day ends: the
 * same rule wherever a round is called coming or past. */

const now = new Date(2026, 10, 4, 10, 0);
const round = (at: Date, all_day: boolean) => ({ scheduled_at: at.toISOString(), all_day });

describe("when a round is over", () => {
  it("ends a timed round when it starts", () => {
    const at = new Date(2026, 10, 4, 9, 0);
    expect(interviewEnds(round(at, false)).getTime()).toBe(at.getTime());
    expect(interviewPast(round(at, false), now)).toBe(true);
    expect(interviewPast(round(new Date(2026, 10, 4, 11, 0), false), now)).toBe(false);
  });

  it("ends an all-day round at the next local midnight, so it is not past at 00:01 of its own day", () => {
    const day = new Date(2026, 10, 4);
    expect(interviewEnds(round(day, true))).toEqual(new Date(2026, 10, 5));
    expect(interviewPast(round(day, true), new Date(2026, 10, 4, 0, 1))).toBe(false);
    expect(interviewPast(round(day, true), new Date(2026, 10, 5, 0, 1))).toBe(true);
  });

  it("never calls a round with no date yet past, and says it has no day", () => {
    const undated = { scheduled_at: null, all_day: false };
    expect(isDated(undated)).toBe(false);
    expect(isDated(round(now, false))).toBe(true);
    expect(interviewPast(undated, new Date(2030, 0, 1))).toBe(false);
    expect(interviewWhen(undated, now)).toBe(msg("applications-round-no-date"));
  });
});

describe("the notes a round starts from", () => {
  const rounds = [
    { id: 11, position: 1, notes: "Screen: met Priya" },
    { id: 12, position: 2, notes: "  \n " },
    { id: 13, position: 3, notes: null },
    { id: 14, position: 4, notes: "Final: CTO" },
  ];

  it("takes the latest earlier round that has notes, skipping blank ones, whatever the list's order", () => {
    expect(notesToStartFrom([...rounds].reverse(), { position: 3 })).toBe("Screen: met Priya\n");
    expect(notesToStartFrom(rounds, { position: 5 })).toBe("Final: CTO\n");
  });

  it("offers the outline to the first round, and never a later round's notes", () => {
    expect(notesToStartFrom(rounds, { position: 1 })).toBe(interviewOutline());
    expect(notesToStartFrom([{ id: 14, position: 4, notes: "Final: CTO" }], { position: 2 })).toBe(interviewOutline());
  });
});

describe("the notes a round keeps", () => {
  it("keeps none for an empty field or the outline as offered, spacing aside", () => {
    expect(notesToKeep("", interviewOutline())).toBeNull();
    expect(notesToKeep("  \n ", "")).toBeNull();
    expect(notesToKeep(interviewOutline(), interviewOutline())).toBeNull();
    expect(notesToKeep(`\n${interviewOutline().replace(/\n\n/g, "\n \n\n")}  `, interviewOutline())).toBeNull();
  });

  it("keeps anything written, trimmed, with or without the outline", () => {
    const written = interviewOutline().replace("\n\n", "\nPriya\n");
    expect(notesToKeep(written, interviewOutline())).toBe(written.trim());
    expect(notesToKeep(" Went well \n", "")).toBe("Went well");
    // The outline typed as the person's own notes, where none was offered, is theirs.
    expect(notesToKeep(interviewOutline(), "")).toBe(interviewOutline().trim());
  });
});

