import { act, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useVisibleInterval } from "./useVisibleInterval";

/* A clock that reads only while the page is visible. A screen that loads on
   its own and refreshes only while something moves turns the clock on with
   `enabled` and waits one interval for its first read (`leading: false`). */

let visibility: DocumentVisibilityState = "visible";
const show = (state: DocumentVisibilityState) =>
  act(() => {
    visibility = state;
    document.dispatchEvent(new Event("visibilitychange"));
  });
const tick = (ms: number) => act(() => vi.advanceTimersByTime(ms));

beforeEach(() => {
  vi.useFakeTimers();
  visibility = "visible";
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
});
afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(document, "visibilityState");
});

it("reads at once on mount, then every interval, by default", () => {
  const poll = vi.fn();
  renderHook(() => useVisibleInterval(poll, 1_000));
  expect(poll).toHaveBeenCalledTimes(1);
  tick(999);
  expect(poll).toHaveBeenCalledTimes(1);
  tick(1);
  expect(poll).toHaveBeenCalledTimes(2);
});

it("with leading: false, waits one interval for its first read, then keeps the cadence", () => {
  const poll = vi.fn();
  renderHook(() => useVisibleInterval(poll, 1_000, { leading: false }));
  expect(poll).not.toHaveBeenCalled();
  tick(999);
  expect(poll).not.toHaveBeenCalled();
  tick(1);
  expect(poll).toHaveBeenCalledTimes(1);
  tick(1_000);
  expect(poll).toHaveBeenCalledTimes(2);
});

it("while not enabled reads nothing, hidden or shown; turned on, it waits one interval; turned off, it stops", () => {
  const poll = vi.fn();
  const { rerender } = renderHook(
    ({ enabled }) => useVisibleInterval(poll, 1_000, { enabled, leading: false }),
    { initialProps: { enabled: false } },
  );
  tick(10_000);
  show("hidden");
  show("visible");
  expect(poll).not.toHaveBeenCalled();

  rerender({ enabled: true });
  expect(poll).not.toHaveBeenCalled();
  tick(999);
  expect(poll).not.toHaveBeenCalled();
  tick(1);
  expect(poll).toHaveBeenCalledTimes(1);

  rerender({ enabled: false });
  tick(10_000);
  show("hidden");
  show("visible");
  expect(poll).toHaveBeenCalledTimes(1);
});

it("turned on again, starts as a mount does: at once by default", () => {
  const poll = vi.fn();
  const { rerender } = renderHook(
    ({ enabled }) => useVisibleInterval(poll, 1_000, { enabled }),
    { initialProps: { enabled: true } },
  );
  expect(poll).toHaveBeenCalledTimes(1);
  rerender({ enabled: false });
  tick(10_000);
  expect(poll).toHaveBeenCalledTimes(1);
  rerender({ enabled: true });
  expect(poll).toHaveBeenCalledTimes(2);
});

it("hidden, reads nothing however long; shown again, reads at once and keeps the cadence from there", () => {
  const poll = vi.fn();
  renderHook(() => useVisibleInterval(poll, 1_000, { leading: false }));
  tick(1_000);
  expect(poll).toHaveBeenCalledTimes(1);

  show("hidden");
  tick(10_000);
  expect(poll).toHaveBeenCalledTimes(1);

  show("visible");
  expect(poll).toHaveBeenCalledTimes(2);
  tick(999);
  expect(poll).toHaveBeenCalledTimes(2);
  tick(1);
  expect(poll).toHaveBeenCalledTimes(3);
});

it("turned on while the page is hidden, reads only once it is shown", () => {
  const poll = vi.fn();
  const { rerender } = renderHook(
    ({ enabled }) => useVisibleInterval(poll, 1_000, { enabled, leading: false }),
    { initialProps: { enabled: false } },
  );
  show("hidden");
  rerender({ enabled: true });
  tick(10_000);
  expect(poll).not.toHaveBeenCalled();
  show("visible");
  expect(poll).toHaveBeenCalledTimes(1);
});

it("with leading: false, StrictMode's practice remount still leaves one clock that waits", () => {
  const poll = vi.fn();
  renderHook(() => useVisibleInterval(poll, 1_000, { leading: false }), { wrapper: StrictMode });
  expect(poll).not.toHaveBeenCalled();
  tick(1_000);
  expect(poll).toHaveBeenCalledTimes(1);
});
