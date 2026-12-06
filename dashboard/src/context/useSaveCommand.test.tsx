import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useJobActions } from "./JobWorkspace";
import { useMissionActions } from "./MissionState";
import { holdRead } from "../hooks/useRoleSaves";
import { useSaveCommand } from "./useSaveCommand";

/* The save command's obligation: a write the server
 * confirmed refreshes the counts and is announced, once the role's writes have
 * all settled; a superseded or failed one announces nothing of its own. The
 * write ordering underneath is the real `useRoleSaves`; only the two
 * announcements are watched. */

vi.mock("./JobWorkspace", () => ({ useJobActions: vi.fn() }));
vi.mock("./MissionState", () => ({ useMissionActions: vi.fn() }));

let refreshStats: ReturnType<typeof vi.fn>;
let savedChanged: ReturnType<typeof vi.fn>;

beforeEach(() => {
  refreshStats = vi.fn();
  savedChanged = vi.fn();
  vi.mocked(useMissionActions).mockReturnValue({ refreshStats } as never);
  vi.mocked(useJobActions).mockReturnValue({ savedChanged } as never);
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

describe("useSaveCommand", () => {
  it("refreshes the counts and announces a save the server confirmed", async () => {
    const { result } = renderHook(() => useSaveCommand());
    const shown: boolean[] = [];
    let outcome: unknown;
    await act(async () => {
      outcome = await result.current({
        jobId: 702, was: false, next: true,
        show: (on) => shown.push(on),
        send: () => Promise.resolve({ job_id: 702, is_favorite: true }),
      });
    });
    expect(outcome).toEqual({ jobId: 702, saved: true, outcome: "saved" });
    expect(shown).toEqual([true]);
    expect(refreshStats).toHaveBeenCalledTimes(1);
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 702, saved: true });
  });

  it("announces only the newest write when an older one fails behind it", async () => {
    const { result } = renderHook(() => useSaveCommand());
    const first = deferred<unknown>();
    const shown: boolean[] = [];
    let save!: Promise<unknown>;
    let unsave!: Promise<unknown>;
    act(() => {
      save = result.current({ jobId: 7, was: false, next: true, show: (on) => shown.push(on), send: () => first.promise });
      unsave = result.current({ jobId: 7, was: true, next: false, show: (on) => shown.push(on), send: () => Promise.resolve(null) });
    });
    await act(async () => first.reject(new Error("offline")));
    await expect(save).resolves.toEqual({ jobId: 7, saved: true, outcome: "superseded" });
    await expect(unsave).resolves.toEqual({ jobId: 7, saved: false, outcome: "saved" });
    // The superseded failure repainted nothing and told no one; the newest
    // write decided, once.
    expect(shown).toEqual([true, false]);
    expect(refreshStats).toHaveBeenCalledTimes(1);
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 7, saved: false });
  });

  it("announces a write that lands under a newer one for the role only with that one, once", async () => {
    const { result } = renderHook(() => useSaveCommand());
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    act(() => {
      void result.current({ jobId: 7, was: false, next: true, show: () => {}, send: () => first.promise });
      void result.current({ jobId: 7, was: true, next: false, show: () => {}, send: () => second.promise });
    });
    await act(async () => first.resolve(null));
    // Announced now, every reader would read the role while the second write
    // is in flight, and could be answered from before it.
    expect(savedChanged).not.toHaveBeenCalled();
    expect(refreshStats).not.toHaveBeenCalled();

    await act(async () => second.resolve(null));
    expect(refreshStats).toHaveBeenCalledTimes(1);
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 7, saved: false });
  });

  it("announces what the server holds when the newest write fails after an older one landed", async () => {
    const { result } = renderHook(() => useSaveCommand());
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    let unsave!: Promise<unknown>;
    act(() => {
      void result.current({ jobId: 7, was: false, next: true, show: () => {}, send: () => first.promise });
      unsave = result.current({ jobId: 7, was: true, next: false, show: () => {}, send: () => second.promise });
    });
    await act(async () => first.resolve(null));
    await act(async () => {
      second.reject(new Error("offline"));
      await expect(unsave).rejects.toThrow("offline");
    });
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 7, saved: true });
  });

  it("holds a role's reads while its writes are in flight, and owes them an announcement even when every write fails", async () => {
    const { result } = renderHook(() => useSaveCommand());
    const write = deferred<unknown>();
    let failed!: Promise<unknown>;
    expect(holdRead(9), "no write, nothing held").toBe(false);
    act(() => {
      failed = result.current({ jobId: 9, was: false, next: true, show: () => {}, send: () => write.promise });
    });
    expect(holdRead(4), "another role's read is not held").toBe(false);
    expect(holdRead(9)).toBe(true);
    expect(holdRead(), "a read of every role is held").toBe(true);
    await act(async () => {
      write.reject(new Error("offline"));
      await expect(failed).rejects.toThrow("offline");
    });
    // The read dropped while the write was in flight is read again.
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 9, saved: false });
    expect(holdRead(9)).toBe(false);
  });

  it("rejects a failed newest write and announces nothing", async () => {
    const { result } = renderHook(() => useSaveCommand());
    const shown: boolean[] = [];
    let failed!: Promise<unknown>;
    act(() => {
      failed = result.current({
        jobId: 9, was: false, next: true,
        show: (on) => shown.push(on),
        send: () => Promise.reject(new Error("offline")),
      });
    });
    await act(async () => { await expect(failed).rejects.toThrow("offline"); });
    // Painted saved, then back to what the server holds.
    expect(shown).toEqual([true, false]);
    expect(refreshStats).not.toHaveBeenCalled();
    expect(savedChanged).not.toHaveBeenCalled();
  });
});
