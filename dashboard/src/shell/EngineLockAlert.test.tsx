import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { webcrypto } from "node:crypto";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

/* A locked tab says, once and for the whole page, that only the app can open
   the Radar again; each screen's own Try again cannot. The lock comes from a
   real refusal in localAuthentication, not a stand-in. */

const LOCKED = /Couldn't reconnect\. Open your Radar from the app\./;
const ticket = "c5".repeat(32);
const keyId = "b4".repeat(16);
const storage = "roleband.local-session";
const copy = "../copy/gen/errors";
/** The engine's answer to a request without a key, or with one it does not know. */
const lockedOut = JSON.stringify({ detail: { code: "engine-locked", params: {}, message: "Engine authentication required" } });

function keep(): void {
  window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: "a7".repeat(32), origin: window.location.origin }));
}

/** Runs `pending` on the fake clock, moving it only when the code under test waits on a timer
 * (as `settle` in localAuthentication.test.ts). */
async function settle<T>(pending: Promise<T>): Promise<T> {
  let done = false;
  const tracked = pending.finally(() => { done = true; });
  tracked.catch(() => {});
  while (!done) {
    await new Promise((resolve) => setImmediate(resolve));
    if (!done && vi.getTimerCount() > 0) await vi.advanceTimersToNextTimerAsync();
  }
  return tracked;
}

beforeEach(() => {
  vi.resetModules();
  vi.stubGlobal("crypto", webcrypto);
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.useRealTimers();
  vi.doUnmock(copy);
});

async function mount() {
  const auth = await import("../api/localAuthentication");
  const { EngineLockAlert } = await import("./EngineLockAlert");
  // From the same fresh module graph as the alert, so both read one toast context.
  const { ToastProvider } = await import("../ui");
  const { Link, MemoryRouter } = await import("react-router-dom");
  render(
    <MemoryRouter initialEntries={["/"]}>
      <ToastProvider>
        <EngineLockAlert />
        <Link to="/pipeline">Pipeline</Link>
      </ToastProvider>
    </MemoryRouter>,
  );
  return auth;
}

it("says to open the Radar from the app once the engine refuses this tab, and stops once the app hands it a ticket", async () => {
  keep();
  // A reply carrying a proof this tab's key did not make: an answer from something that is not the engine.
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { headers: { "X-RoleBand-Proof": "00".repeat(32) } })));
  const { captureBrowserHandoff, localFetch } = await mount();
  expect(screen.queryByRole("alert")).toBeNull();

  await act(async () => { await expect(localFetch("/api/read")).rejects.toThrow("engine-identity-unverified"); });
  expect((await screen.findByRole("alert")).textContent).toMatch(LOCKED);
  await act(async () => { await expect(localFetch("/api/other")).rejects.toThrow(); });
  expect(screen.getAllByRole("alert")).toHaveLength(1);

  // Leaving a screen takes its toasts; the lock is still there, so the next screen says it again.
  await userEvent.click(screen.getByRole("link", { name: "Pipeline" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(LOCKED);
  expect(screen.getAllByRole("alert")).toHaveLength(1);

  window.history.replaceState(null, "", `/#roleband=${ticket}`);
  act(() => captureBrowserHandoff());
  expect(screen.queryByRole("alert")).toBeNull();
});

it("says so when a new engine refuses the key an earlier engine gave this tab", async () => {
  keep();
  // A new engine knows none of an earlier engine's keys: it answers 401 without a proof, and the tab
  // signs once more, in a later second, before it locks.
  const network = vi.fn(async () => new Response(lockedOut, { status: 401 }));
  vi.stubGlobal("fetch", network);
  const { engineLocked, localFetch } = await mount();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date", "performance"] });
  vi.setSystemTime(1_800_000_000_400);
  await act(async () => { await expect(settle(localFetch("/api/read"))).rejects.toThrow("engine-identity-unverified"); });
  vi.useRealTimers();
  expect(network).toHaveBeenCalledTimes(2);
  expect(engineLocked()).toBe(true);
  expect(window.sessionStorage.getItem(storage)).toBeNull();
  expect((await screen.findByRole("alert")).textContent).toMatch(LOCKED);
});

it("says so for a tab with no key that the engine refuses, as a bookmark opened in a new tab", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(lockedOut, { status: 401 })));
  const { localFetch } = await mount();
  await act(async () => { expect((await localFetch("/api/read")).status).toBe(401); });
  expect((await screen.findByRole("alert")).textContent).toMatch(LOCKED);
});

it("stays quiet, and keeps the key, when a signed request gets no answer", async () => {
  keep();
  const network = vi.fn(async (_url: string, _init?: RequestInit) => { throw new TypeError("Failed to fetch"); });
  vi.stubGlobal("fetch", network);
  const { engineLocked, localFetch } = await mount();
  await act(async () => { await expect(localFetch("/api/read")).rejects.toThrow("Failed to fetch"); });
  expect(new Headers(network.mock.calls[0]?.[1]?.headers).get("Authorization")).toMatch(new RegExp(`^RoleBand ${keyId}:`));
  expect(engineLocked()).toBe(false);
  expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
  expect(screen.queryByRole("alert")).toBeNull();
});

it("still says so when its copy can no longer be fetched by the time the tab locks, as after an update", async () => {
  let updated = false;
  const loaded = vi.fn();
  vi.doMock(copy, async () => {
    if (updated) throw new TypeError("Failed to fetch dynamically imported module");
    const actual = await vi.importActual<typeof import("../copy/gen/errors")>(copy);
    loaded();
    return actual;
  });
  keep();
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { headers: { "X-RoleBand-Proof": "00".repeat(32) } })));
  const { localFetch } = await mount();
  await vi.waitFor(() => expect(loaded).toHaveBeenCalled());
  // The engine was updated: the page's old chunks are gone from the server.
  updated = true;
  await act(async () => { await expect(localFetch("/api/read")).rejects.toThrow("engine-identity-unverified"); });
  expect((await screen.findByRole("alert")).textContent).toMatch(LOCKED);
});

it("stays quiet, without an unhandled failure, when its copy cannot be loaded at all", async () => {
  vi.doMock(copy, () => { throw new TypeError("Failed to fetch dynamically imported module"); });
  const unhandled = vi.fn();
  process.on("unhandledRejection", unhandled);
  try {
    keep();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { headers: { "X-RoleBand-Proof": "00".repeat(32) } })));
    const { engineLocked, localFetch } = await mount();
    await act(async () => { await expect(localFetch("/api/read")).rejects.toThrow("engine-identity-unverified"); });
    expect(engineLocked()).toBe(true);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)); });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(unhandled).not.toHaveBeenCalled();
  } finally {
    process.off("unhandledRejection", unhandled);
  }
});
