import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/* motion's `animate` stands in for the browser's Web Animations here: each
 * call is recorded with what it animates, and is cancelled or finished by
 * hand. */
const calls: { frames: Record<string, string[]>; cancelled: boolean; finish: () => void }[] = [];
vi.mock("motion/mini", () => ({
  animate: (_element: Element, frames: Record<string, string[]>) => {
    let finish!: () => void;
    const finished = new Promise<void>((resolve) => {
      finish = resolve;
    });
    const call = { frames, cancelled: false, finish };
    calls.push(call);
    return {
      cancel: () => {
        call.cancelled = true;
      },
      then: (done: () => void) => finished.then(done),
    };
  },
}));

const { play, stopPlaying } = await import("./motionPlay");
const ease = [0.22, 1, 0.36, 1] as const;

describe("motion played on an element", () => {
  const animate = Element.prototype.animate;
  beforeEach(() => {
    calls.length = 0;
    Element.prototype.animate = vi.fn();
  });
  afterEach(() => {
    Element.prototype.animate = animate;
  });

  it("stops only the properties named, so a card's shift leaves its lift's shadow running", () => {
    const card = document.createElement("div");
    void play(card, { transform: ["translate(40px, 0px)", "none"], boxShadow: ["0 8px 24px black", "none"] }, { duration: 200, ease });
    expect(calls.map((call) => Object.keys(call.frames))).toEqual([["transform"], ["boxShadow"]]);

    stopPlaying(card, ["transform"]);
    expect(calls.map((call) => call.cancelled)).toEqual([true, false]);

    stopPlaying(card);
    expect(calls.map((call) => call.cancelled)).toEqual([true, true]);
  });

  it("a new shift replaces the running one and keeps the shadow, and resolves once both have ended", async () => {
    const card = document.createElement("div");
    let ended = false;
    void play(card, { transform: ["translate(40px, 0px)", "none"], boxShadow: ["0 8px 24px black", "none"] }, { duration: 200, ease })
      .then(() => {
        ended = true;
      });
    void play(card, { transform: ["translate(0px, 30px)", "none"] }, { duration: 200, ease });
    expect(calls.map((call) => call.cancelled)).toEqual([true, false, false]);

    calls[2].finish();
    await Promise.resolve();
    expect(ended, "the shadow still plays").toBe(false);
    calls[1].finish();
    await vi.waitFor(() => expect(ended).toBe(true));
  });

  it("takes a finished property's last frame off the element, but not one something newer plays", async () => {
    const card = document.createElement("div");
    void play(card, { opacity: ["0", "1"] }, { duration: 200, ease });
    card.style.opacity = "1";
    calls[0].finish();
    await vi.waitFor(() => expect(card.style.opacity).toBe(""));

    void play(card, { transform: ["translate(40px, 0px)", "none"] }, { duration: 200, ease });
    void play(card, { transform: ["translate(0px, 30px)", "none"] }, { duration: 200, ease });
    card.style.transform = "translate(0px, 30px)";
    calls[1].finish();
    await Promise.resolve();
    await Promise.resolve();
    expect(card.style.transform, "the newer shift still holds it").toBe("translate(0px, 30px)");
  });
});
