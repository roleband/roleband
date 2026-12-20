import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { PIPELINE_FILTERED_VIEWS, pipelineViewScope } from "./pipelineViews";

/* The server refuses a filter memory key it does not list, and every
 * test here fakes that server, so a view whose key only the dashboard knows
 * passes its tests while its filters are lost on every reload. The list is
 * shared with the backend, whose half (`test_view_choices.py`) keeps it equal
 * to what the server accepts. */
const ACCEPTED: string[] = JSON.parse(
  readFileSync(resolve(__dirname, "../../../backend/tests/fixtures/filter_memory_keys.json"), "utf8"),
);

describe("filter memory keys", () => {
  it("names a key the server accepts for every pipeline view that remembers its filters", () => {
    const keys = [...PIPELINE_FILTERED_VIEWS].map((view) => `${pipelineViewScope(view)}:params`);
    expect(keys.filter((key) => !ACCEPTED.includes(key))).toEqual([]);
  });
});
