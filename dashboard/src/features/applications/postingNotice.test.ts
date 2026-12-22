import { describe, expect, it } from "vitest";
import { jobDetailFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { cardNoticeKind, postingNotice } from "./postingNotice";

/* The line a posting's own state earns. It is read from the posting, never
 * from the application, so no stage, star or move can take it away. */

const NOW = new Date("2026-12-04T10:00:00Z");
const day = (n: number) => new Date(NOW.getTime() + n * 86_400_000).toISOString();

describe("the posting's state", () => {
  it("says a closing and how long ago it was", () => {
    const notice = postingNotice(
      jobDetailFixture({ status: "closed", closed_at: day(-9) }),
      NOW,
    );
    expect(notice).toEqual({
      kind: "closed",
      text: msg("applications-posting-closed", { ago: "9 days ago" }),
    });
  });

  it("says a closing whose day was never recorded, without a count", () => {
    const notice = postingNotice(jobDetailFixture({ status: "closed", closed_at: null }), NOW);
    expect(notice).toEqual({ kind: "closed", text: msg("applications-posting-closed-undated") });
  });

  it("counts no negative days when a closing is stamped ahead of this clock", () => {
    const notice = postingNotice(jobDetailFixture({ status: "closed", closed_at: day(2) }), NOW);
    expect(notice?.text).toBe(msg("applications-posting-closed", { ago: "today" }));
  });

  it("reads the reader's calendar day, so a closing last night is yesterday's", () => {
    // Two hours apart, one midnight between them: counting elapsed time would
    // call this one today's.
    const lastNight = new Date(2026, 11, 3, 23, 0);
    const thisMorning = new Date(2026, 11, 4, 1, 0);
    const notice = postingNotice(
      jobDetailFixture({ status: "closed", closed_at: lastNight.toISOString() }),
      thisMorning,
    );
    expect(notice?.text).toBe(msg("applications-posting-closed", { ago: "yesterday" }));
  });

  it("qualifies a role nobody checks any more instead of letting it read as listed", () => {
    const notice = postingNotice(
      jobDetailFixture({ status: "open", company: "openai", company_unfollowed: true, last_seen: "2026-11-20T00:00:00Z" }),
      NOW,
    );
    expect(notice?.kind).toBe("unscanned");
    expect(notice?.text).toContain("no longer scanned");
  });

  it("leads with the closing when the company is unfollowed too", () => {
    const notice = postingNotice(
      jobDetailFixture({ status: "closed", closed_at: day(-1), company_unfollowed: true }),
      NOW,
    );
    expect(notice).toEqual({
      kind: "closed",
      text: msg("applications-posting-closed", { ago: "yesterday" }),
    });
  });

  it("says nothing about a posting that is listed and checked", () => {
    expect(postingNotice(jobDetailFixture({ status: "open" }), NOW)).toBeNull();
  });
});

describe("a role its company took to a new careers page", () => {
  const closed = jobDetailFixture({ status: "closed", closed_at: day(-1) });

  it("reads as moved, never as closed", () => {
    expect(postingNotice(closed, NOW, { job_id: 7, certain: true }))
      .toEqual({ kind: "moved", text: msg("applications-posting-moved") });
  });

  it("claims no more than it knows when only the title matches", () => {
    expect(postingNotice(closed, NOW, { job_id: 7, certain: false }))
      .toEqual({ kind: "maybe_moved", text: msg("applications-posting-moved-unsure") });
  });

  it("marks the card the same way, and a role that did not move as before", () => {
    const card = { posting_status: "closed", company_unfollowed: false };
    expect(cardNoticeKind({ ...card, moved_to: { job_id: 7, certain: true } })).toBe("moved");
    expect(cardNoticeKind({ ...card, moved_to: { job_id: 7, certain: false } })).toBe("maybe_moved");
    expect(cardNoticeKind({ ...card, moved_to: null })).toBe("closed");
  });
});
