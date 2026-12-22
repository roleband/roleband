import { renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { useRoleLink } from "./roleLink";

/* A role opened from a pipeline view opens its posting over the view, on the
 * tab its stage asks for, and carries nothing else. */

const card = (job_id: number, company = "acme", stage: "saved" | "applied" = "applied") => ({ job_id, company, stage });

function link(at: string | { pathname: string; state: unknown } = "/pipeline/board") {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[at]}>{children}</MemoryRouter>
  );
  return renderHook(() => useRoleLink(), { wrapper }).result.current;
}

describe("a role's link from a pipeline view", () => {
  it("opens the role's posting over the view, and carries no list to step along", () => {
    const to = link()(card(1, "a"));
    expect(to.to).toEqual({ pathname: "/company/a/job/1", search: "?tab=workspace" });
    expect(to.state.backgroundLocation).toMatchObject({ pathname: "/pipeline/board" });
    expect(Object.keys(to.state), "the view's order is not handed to the cover").toEqual(["backgroundLocation"]);
  });

  it("opens a saved role on its posting and a pursued one on the person's own work", () => {
    expect(link()(card(1, "a", "saved")).to.search).toBe("?tab=posting");
    expect(link()(card(1, "a", "applied")).to.search).toBe("?tab=workspace");
  });

  it("takes the tab it is asked for", () => {
    expect(link()(card(1, "a", "applied"), "posting").to.search).toBe("?tab=posting");
  });
});

describe("a role's link from another role", () => {
  it("takes the place of a role that is the page itself, stacking nothing on it", () => {
    expect(link("/company/acme/job/1")(card(2)).state).toEqual({ steppedFrom: "posting" });
  });

  it("keeps the view under a role that covers it", () => {
    const behind = { pathname: "/pipeline/board" };
    const to = link({ pathname: "/company/acme/job/1", state: { backgroundLocation: behind } })(card(2));
    expect(to.state).toEqual({ backgroundLocation: behind });
  });
});
