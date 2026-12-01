import { act, render } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigate, type Location, type NavigateFunction } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { JobWorkspaceProvider, useJobActions } from "./JobWorkspace";

/* Where a posting opens, by where it was opened from. A list stays mounted
 * under the cover that opens over it. A posting that is the page itself has
 * nothing under it to keep, so the next posting takes its place as the page;
 * stacking a second cover there would open the screen again for every link
 * followed. */

vi.mock("../api", () => ({
  api: {
    markJobViewed: vi.fn().mockResolvedValue({}),
    compareSelection: vi.fn().mockResolvedValue({ job_ids: [] }),
    setCompareSelection: vi.fn(),
  },
}));

let verbs: ReturnType<typeof useJobActions>;
let here: Location;
let go: NavigateFunction;

function Probe() {
  verbs = useJobActions();
  here = useLocation();
  go = useNavigate();
  return null;
}

type Entry = string | { pathname: string; state: unknown };

function mountAt(entry: Entry, before: Entry[] = []) {
  render(
    <MemoryRouter initialEntries={[...before, entry]} initialIndex={before.length}>
      <JobWorkspaceProvider>
        <Probe />
      </JobWorkspaceProvider>
    </MemoryRouter>,
  );
}

const state = () => here.state as { backgroundLocation?: { pathname: string }; steppedFrom?: string } | null;

beforeEach(() => {
  vi.clearAllMocks();
});

describe("openJob", () => {
  it("from a list, opens a cover over that list and carries nothing but the list it covers", () => {
    mountAt("/");
    act(() => verbs.openJob(7, "acme"));
    expect(here.pathname).toBe("/company/acme/job/7");
    expect(state()?.backgroundLocation?.pathname).toBe("/");
    expect(Object.keys(here.state as object), "no rows to step along travel with the cover").toEqual(["backgroundLocation"]);
    expect(state()?.steppedFrom).toBeUndefined();
    expect(api.markJobViewed).toHaveBeenCalledWith(7);
  });

  it("from a posting that is the page, takes its place as the page, one entry on", () => {
    mountAt("/company/acme/job/7");
    act(() => verbs.openJob(9, "globex"));
    expect(here.pathname).toBe("/company/globex/job/9");
    expect(state()?.backgroundLocation, "no cover over the first posting").toBeUndefined();
    expect(state()?.steppedFrom, "so Back knows the first posting is one entry back").toBe("posting");
  });

  it("the short address of a posting is the page too", () => {
    mountAt("/job/7");
    act(() => verbs.openJob(9));
    expect(here.pathname).toBe("/job/9");
    expect(state()?.backgroundLocation).toBeUndefined();
    expect(state()?.steppedFrom).toBe("posting");
  });

  it("from a posting's cover over a list, stays a cover over that list", () => {
    mountAt({ pathname: "/company/acme/job/7", state: { backgroundLocation: { pathname: "/pipeline", search: "", hash: "", state: null, key: "list" } } });
    act(() => verbs.openJob(9, "globex"));
    expect(here.pathname).toBe("/company/globex/job/9");
    expect(state()?.backgroundLocation?.pathname).toBe("/pipeline");
    expect(state()?.steppedFrom).toBeUndefined();
  });

  it("from the comparison, a role still stacks on it", () => {
    mountAt("/compare");
    act(() => verbs.openJob(9, "globex"));
    expect(state()?.backgroundLocation?.pathname).toBe("/compare");
    expect(state()?.steppedFrom).toBeUndefined();
  });
});

/* A posting that belongs to another page (a top pick opened from a
 * notification belongs to Top picks) is read as if the reader had gone to that
 * page and opened it there: Back closes the posting onto the page, and Back
 * again returns to where the reader was. */
describe("openJob over a named page", () => {
  const back = () => act(() => go(-1));

  it("from elsewhere, enters the page, covers it with the posting, and Back walks out the same way", () => {
    mountAt("/notifications", ["/radar"]);
    act(() => verbs.openJob(303, "stripe", { over: "/top-picks" }));
    expect(here.pathname).toBe("/company/stripe/job/303");
    expect(state()?.backgroundLocation?.pathname, "the posting covers Top picks").toBe("/top-picks");
    expect(api.markJobViewed).toHaveBeenCalledWith(303);
    back();
    expect(here.pathname, "closing the posting lands on Top picks").toBe("/top-picks");
    expect(state()?.backgroundLocation).toBeUndefined();
    back();
    expect(here.pathname, "and Back again returns to where the reader was").toBe("/notifications");
  });

  it("from a posting's cover over another list, the posting still covers the named page", () => {
    mountAt({ pathname: "/company/acme/job/7", state: { backgroundLocation: { pathname: "/", search: "", hash: "", state: null, key: "list" } } });
    act(() => verbs.openJob(303, "stripe", { over: "/top-picks" }));
    expect(state()?.backgroundLocation?.pathname).toBe("/top-picks");
    back();
    expect(here.pathname).toBe("/top-picks");
  });

  it("already on that page, opens one cover over it and adds no second visit to it", () => {
    mountAt("/top-picks", ["/radar"]);
    act(() => verbs.openJob(303, "stripe", { over: "/top-picks" }));
    expect(state()?.backgroundLocation?.pathname).toBe("/top-picks");
    back();
    expect(here.pathname).toBe("/top-picks");
    back();
    expect(here.pathname).toBe("/radar");
  });

  it("from a posting already covering that page, stays one cover over it", () => {
    const topPicks = { pathname: "/top-picks", search: "", hash: "", state: null, key: "picks" };
    mountAt({ pathname: "/company/acme/job/7", state: { backgroundLocation: topPicks } }, ["/top-picks"]);
    act(() => verbs.openJob(303, "stripe", { over: "/top-picks" }));
    expect(state()?.backgroundLocation?.pathname).toBe("/top-picks");
    back();
    expect(here.pathname, "Back returns to the posting this one replaced, not a second Top picks").toBe("/company/acme/job/7");
  });
});
