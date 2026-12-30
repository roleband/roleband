import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { api, type AgentAccessState } from "../../api";
import { agentAccessFixture } from "../../test/fixtures";
import { useAssistants } from "./HandOff";

/* What the hand-off promises follows what the engine would take: a draft that
   comes back to the role only where every assistant that can take the work may
   put one there. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: { agentAccess: vi.fn() },
}));

type App = AgentAccessState["apps"][number];
const connected = (app: App["app"], own: Partial<App> = {}): Partial<Record<App["app"], Partial<App>>> => ({ [app]: { connection: "connected", ...own } });
const state = (over: Partial<AgentAccessState>, apps: Partial<Record<App["app"], Partial<App>>>): AgentAccessState => ({
  ...agentAccessFixture, enabled: true, allow_writes: true, ...over,
  apps: agentAccessFixture.apps.map((app) => ({ ...app, ...apps[app.app] })),
});
const own = agentAccessFixture.apps[0];
const all = agentAccessFixture;

async function adds(access: AgentAccessState): Promise<boolean> {
  vi.mocked(api.agentAccess).mockResolvedValue(access);
  const { result } = renderHook(() => useAssistants(true));
  await waitFor(() => expect(result.current).not.toBeNull());
  return result.current!.adds;
}

describe("whether a draft comes back to the role", () => {
  it("does with an assistant connected and nothing withheld", async () => {
    expect(await adds(state({}, connected("claude-code")))).toBe(true);
  });

  it.each(["candidate", "private_pursuit"] as const)("does not while %s stays on this computer or is not shared", async (name) => {
    for (const choice of ["local_only", "not_shared"] as const) {
      expect(await adds(state({ categories: { ...all.categories, [name]: choice } }, connected("claude-code"))), choice).toBe(false);
    }
  });

  it("does not while no assistant may change the pipeline", async () => {
    expect(await adds(state({ allow_writes: false }, connected("claude-code")))).toBe(false);
    expect(await adds(state({ groups: { ...all.groups, tracking_progress: "off" } }, connected("claude-code")))).toBe(false);
  });

  it("does not while the connected assistant's own choices withhold it", async () => {
    expect(await adds(state({}, connected("claude-code", { groups: { ...own.groups, tracking_progress: "off" } })))).toBe(false);
    expect(await adds(state({}, connected("claude-code", { categories: { ...own.categories, candidate: "not_shared" } })))).toBe(false);
  });

  it("is not promised when one of two assistants may not, and heeds none that is not connected", async () => {
    const refused = { groups: { ...own.groups, tracking_progress: "off" as const } };
    expect(await adds(state({}, { ...connected("claude-code"), ...connected("codex", refused) }))).toBe(false);
    expect(await adds(state({}, { ...connected("claude-code"), codex: refused }))).toBe(true);
  });
});
