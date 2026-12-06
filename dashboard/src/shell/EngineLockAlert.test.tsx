import { act, render, screen } from "@testing-library/react";
import { webcrypto } from "node:crypto";
import { beforeEach, expect, it, vi } from "vitest";

/* A locked tab says, once and for the whole page, that only the app can open
   the Radar again; each screen's own Try again cannot. The lock comes from a
   real refusal in localAuthentication, not a stand-in. */

const LOCKED = /Couldn't reconnect\. Open your Radar from the app\./;
const ticket = "c5".repeat(32);

beforeEach(() => {
  vi.resetModules();
  vi.stubGlobal("crypto", webcrypto);
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

async function mount() {
  const auth = await import("../api/localAuthentication");
  const { EngineLockAlert } = await import("./EngineLockAlert");
  // From the same fresh module graph as the alert, so both read one toast context.
  const { ToastProvider } = await import("../ui");
  render(<ToastProvider><EngineLockAlert /></ToastProvider>);
  return auth;
}

it("says to open the Radar from the app once the engine refuses this tab, and stops once the app hands it a ticket", async () => {
  window.sessionStorage.setItem("roleband.local-session", JSON.stringify({ key_id: "b4".repeat(16), secret: "a7".repeat(32), origin: window.location.origin }));
  // A reply that does not prove the engine's key: what an earlier engine's key meets at a reused address.
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { headers: { "X-RoleBand-Proof": "00".repeat(32) } })));
  const { captureBrowserHandoff, localFetch } = await mount();
  expect(screen.queryByRole("alert")).toBeNull();

  await act(async () => { await expect(localFetch("/api/read")).rejects.toThrow("engine-identity-unverified"); });
  expect((await screen.findByRole("alert")).textContent).toMatch(LOCKED);
  await act(async () => { await expect(localFetch("/api/other")).rejects.toThrow(); });
  expect(screen.getAllByRole("alert")).toHaveLength(1);

  window.history.replaceState(null, "", `/#roleband=${ticket}`);
  act(() => captureBrowserHandoff());
  expect(screen.queryByRole("alert")).toBeNull();
});

it("stays quiet when a request fails for any other reason", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
  const { localFetch } = await mount();
  await act(async () => { await expect(localFetch("/api/read")).rejects.toThrow("Failed to fetch"); });
  expect(screen.queryByRole("alert")).toBeNull();
});
