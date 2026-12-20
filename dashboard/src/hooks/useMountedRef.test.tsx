import { render } from "@testing-library/react";
import { StrictMode, useEffect } from "react";
import { describe, expect, it } from "vitest";
import { useMountedRef } from "./useMountedRef";

describe("useMountedRef", () => {
  it("is true once mounted, after StrictMode's extra cleanup too, and false once unmounted", () => {
    const refs: { current: boolean }[] = [];
    const seen: boolean[] = [];
    function Reader() {
      const ref = useMountedRef();
      useEffect(() => {
        refs.push(ref);
        seen.push(ref.current);
      });
      return null;
    }
    const { unmount } = render(<StrictMode><Reader /></StrictMode>);

    expect(seen[seen.length - 1]).toBe(true);
    unmount();
    expect(refs[refs.length - 1].current).toBe(false);
  });
});
