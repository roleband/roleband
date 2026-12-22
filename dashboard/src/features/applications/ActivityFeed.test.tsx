import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ActivityItem } from "../../api";
import { msg } from "../../test/msg";
import type { ActivityEvent } from "./activity";
import { ActivityFeed } from "./ActivityFeed";

/* History says where a change to a round came from: the person's calendar,
 * a recruiter's mail an assistant read, or nothing for one made here. */

const NOW = new Date("2026-11-24T12:00:00Z");

const roundEvent = (id: number, source: ActivityEvent["source"], label: string): ActivityEvent => ({
  kind: "event", id, created_at: `2026-11-2${id}T10:00:00Z`, actor: "user", source, event_type: "updated",
  from_stage: "interviewing", to_stage: "interviewing", changed: ["interviews"],
  interview: { id: 10 + id, action: "dated", label, scheduled_at: "2026-12-01T15:00:00Z", all_day: false },
});
const comment = (id: number): ActivityItem => ({
  kind: "comment", id, created_at: `2026-11-2${id}T11:00:00Z`, actor: "user", source: "app", body: `Note ${id}`, edited_at: null,
});

function showHistory(items: ActivityItem[]) {
  render(
    <ActivityFeed jobId={101} items={items} detail={{ stages_reached: [], interviews: [] }} now={NOW}
                  onAdd={vi.fn()} onEdit={vi.fn()} onDelete={vi.fn()} />,
  );
}

const lineOf = (label: string) => screen.getByText(msg("applications-feed-round-dated", { label })).closest("li");

describe("a round's change in History", () => {
  it("names the calendar or the mail it came from, and no source for the person's own", () => {
    showHistory([roundEvent(3, "calendar", "Panel"), comment(3), roundEvent(2, "mail", "Screen"), comment(2), roundEvent(1, "app", "Final")]);

    expect(lineOf("Panel")).toHaveTextContent(msg("applications-feed-from-calendar"));
    expect(lineOf("Panel")).not.toHaveTextContent(msg("applications-feed-from-mail"));
    expect(lineOf("Screen")).toHaveTextContent(msg("applications-feed-from-mail"));
    expect(lineOf("Screen")).not.toHaveTextContent(msg("applications-feed-from-calendar"));
    expect(lineOf("Final")).not.toHaveTextContent(msg("applications-feed-from-calendar"));
    expect(lineOf("Final")).not.toHaveTextContent(msg("applications-feed-from-mail"));
  });
});
