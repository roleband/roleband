import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { prefersReducedMotion, usePrefersReducedMotion } from "./reducedMotion";

const QUERY = "(prefers-reduced-motion: reduce)";

/** A `matchMedia` whose reduced-motion answer the test sets, and which tells
 *  its listeners when that answer changes. Every other query answers false. */
function motionSetting(reduce: boolean) {
  const listeners = new Set<() => void>();
  const asked: string[] = [];
  const state = { reduce };
  vi.stubGlobal("matchMedia", (query: string) => {
    asked.push(query);
    return {
      media: query,
      get matches() {
        return query === QUERY && state.reduce;
      },
      addEventListener: (_type: string, listener: () => void) => void listeners.add(listener),
      removeEventListener: (_type: string, listener: () => void) => void listeners.delete(listener),
    };
  });
  return {
    asked,
    listeners,
    set(next: boolean) {
      state.reduce = next;
      for (const listener of [...listeners]) listener();
    },
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("prefersReducedMotion", () => {
  it("answers the reduced-motion media query, and no other", () => {
    const setting = motionSetting(true);
    expect(prefersReducedMotion()).toBe(true);
    expect(setting.asked).toEqual([QUERY]);
  });

  it("is false for a person who has not asked for it", () => {
    motionSetting(false);
    expect(prefersReducedMotion()).toBe(false);
  });

  it("reads at each call, so a later call sees a changed setting", () => {
    const setting = motionSetting(false);
    expect(prefersReducedMotion()).toBe(false);
    setting.set(true);
    expect(prefersReducedMotion()).toBe(true);
  });

  it("is false, without throwing, where matchMedia is missing", () => {
    vi.stubGlobal("matchMedia", undefined);
    expect(window.matchMedia).toBeUndefined();
    expect(prefersReducedMotion()).toBe(false);
  });
});

describe("usePrefersReducedMotion", () => {
  it("starts with the setting's answer", () => {
    motionSetting(true);
    expect(renderHook(() => usePrefersReducedMotion()).result.current).toBe(true);
  });

  it("follows the setting when it changes, both ways", () => {
    const setting = motionSetting(false);
    const { result } = renderHook(() => usePrefersReducedMotion());
    expect(result.current).toBe(false);
    act(() => setting.set(true));
    expect(result.current).toBe(true);
    act(() => setting.set(false));
    expect(result.current).toBe(false);
  });

  it("stops listening when its component leaves", () => {
    const setting = motionSetting(false);
    const { unmount } = renderHook(() => usePrefersReducedMotion());
    expect(setting.listeners.size).toBe(1);
    unmount();
    expect(setting.listeners.size).toBe(0);
  });

  it("is false, without throwing, where matchMedia is missing", () => {
    vi.stubGlobal("matchMedia", undefined);
    expect(renderHook(() => usePrefersReducedMotion()).result.current).toBe(false);
  });
});
