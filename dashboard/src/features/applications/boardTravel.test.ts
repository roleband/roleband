import { describe, expect, it } from "vitest";
import { planTravel } from "./boardTravel";
import type { Box } from "../../ui/motionPlay";

const box = (left: number, top: number): Box => ({ left, top, width: 260, height: 90 });
const frame: Box = { left: 0, top: 120, width: 1200, height: 700 };

describe("a moved card's journey on the Board", () => {
  // Card 7 leaves Researching (x 20) for Applied (x 300); card 8 under it in
  // Researching closes up, card 9 in Applied makes room, card 10 stays put.
  const from = new Map([
    ["7", box(500, 380)],
    ["8", box(20, 400)],
    ["9", box(300, 200)],
    ["10", box(600, 200)],
  ]);
  const to = new Map([
    ["7", box(300, 200)],
    ["8", box(20, 300)],
    ["9", box(300, 300)],
    ["10", box(600, 200)],
  ]);

  it("travels from where it was drawn, the place it was let go, to where it rests", () => {
    const plans = planTravel({ from, to, moving: "7", frame });
    const card = plans.find((plan) => plan.key === "7")!;
    expect(card).toEqual({ key: "7", kind: "travel", from: box(500, 380), to: box(300, 200) });
  });

  it("moves the cards around both places by the room they gain or give, and leaves the rest", () => {
    const plans = planTravel({ from, to, moving: "7", frame });
    expect(plans.filter((plan) => plan.kind === "shift").map((plan) => [plan.key, plan.from.top, plan.to.top]))
      .toEqual([["8", 400, 300], ["9", 200, 300]]);
    expect(plans.some((plan) => plan.key === "10")).toBe(false);
  });

  it("does not fly to a place out of view: it fades in there instead", () => {
    const far = new Map(to).set("7", box(1400, 200));
    expect(planTravel({ from, to: far, moving: "7", frame }).find((plan) => plan.key === "7")!.kind).toBe("appear");
    const under = new Map(to).set("7", box(300, 60));
    expect(planTravel({ from, to: under, moving: "7", frame }).find((plan) => plan.key === "7")!.kind).toBe("appear");
    expect(planTravel({ from, to, moving: "7", frame: null }).find((plan) => plan.key === "7")!.kind).toBe("appear");
  });

  it("carries a held card on to a place only partly in view, and fades it in only where none of it shows", () => {
    // Offer's column starts 60 px before the frame's right edge.
    const edge = new Map(to).set("7", box(1140, 200));
    expect(planTravel({ from, to: edge, moving: "7", frame, carried: true }).find((plan) => plan.key === "7")!.kind).toBe("travel");
    expect(planTravel({ from, to: edge, moving: "7", frame }).find((plan) => plan.key === "7")!.kind, "a menu move keeps to places wholly in view").toBe("appear");
    const past = new Map(to).set("7", box(1210, 200));
    expect(planTravel({ from, to: past, moving: "7", frame, carried: true }).find((plan) => plan.key === "7")!.kind).toBe("appear");
  });

  it("plans nothing for a card that leaves the board or comes onto it", () => {
    const gone = new Map(to);
    gone.delete("7");
    expect(planTravel({ from, to: gone, moving: "7", frame }).some((plan) => plan.key === "7")).toBe(false);
    const fresh = new Map(to).set("11", box(20, 500));
    expect(planTravel({ from, to: fresh, moving: "7", frame }).some((plan) => plan.key === "11")).toBe(false);
  });

  it("plans nothing when nothing moved", () => {
    expect(planTravel({ from, to: from, moving: "7", frame })).toEqual([]);
  });
});
