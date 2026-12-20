import { describe, expect, it, vi } from "vitest";
import { draftGuard } from "./draftGuard";

/* The one rule every Pipeline window holding a draft closes by: a press
 * outside closes only an untouched window, Cancel and Escape close a changed
 * one, and nothing closes a window whose save is on its way. */

describe("draftGuard", () => {
  it.each([
    { changed: false, saving: false, scrim: true, closes: true },
    { changed: true, saving: false, scrim: false, closes: true },
    { changed: false, saving: true, scrim: false, closes: false },
    { changed: true, saving: true, scrim: false, closes: false },
  ])("changed $changed, saving $saving: a press outside closes $scrim, Cancel closes $closes", ({ changed, saving, scrim, closes }) => {
    const onClose = vi.fn();
    const guard = draftGuard({ changed, saving, onClose });

    expect(guard.closeOnScrim).toBe(scrim);
    guard.dismiss();
    expect(onClose).toHaveBeenCalledTimes(closes ? 1 : 0);
  });
});
