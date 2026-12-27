import { describe, expect, it } from "vitest";
import { firstSetupStateFixture, scopeCatalogFixture } from "../../../test/fixtures";
import { handOff, radarValues } from "./handOff";
import {
  ANSWERS,
  FIELD_DOTS,
  LIVE_WINDOW_MS,
  READY_AT,
  THINNED_AT_READY,
  assistantView,
  doorsView,
  firstOpenStep,
  lightDot,
  linePosition,
  stepsLeft,
  thinnedDots,
  thinningOrder,
  type Answer,
} from "./setupView";

const NOW = Date.parse("2026-12-07T12:00:00Z");

const setupStateFixture = (
  saved: readonly Answer[] = [],
  options: Parameters<typeof firstSetupStateFixture>[1] = {},
) => firstSetupStateFixture([...saved], { now: NOW, ...options });

const DECIDING: Answer[] = ["track", "level", "places"];

describe("assistantView", () => {
  it("shows the sentence to say while nothing is saved and no assistant is at setup", () => {
    expect(assistantView({ state: setupStateFixture(), now: NOW })).toEqual({ state: "first" });
  });

  it("is starting once an assistant calls and has saved nothing, and not after the live window", () => {
    expect(assistantView({ state: setupStateFixture([], { minutes: 1 }), now: NOW })).toEqual({ state: "starting", at: 0 });
    const windowMinutes = LIVE_WINDOW_MS / 60_000;
    expect(assistantView({ state: setupStateFixture([], { minutes: windowMinutes }), now: NOW }).state).toBe("starting");
    expect(assistantView({ state: setupStateFixture([], { minutes: windowMinutes + 1 / 60 }), now: NOW })).toEqual({ state: "first" });
  });

  it("moves the mark one seventh of the way to rest per answer, the pay floor and companies included", () => {
    const three = assistantView({ state: setupStateFixture(DECIDING, { minutes: 2 }), now: NOW });
    expect(three).toEqual({ state: "knowing", at: (READY_AT * 3) / 7 });
    const withPay = assistantView({ state: setupStateFixture([...DECIDING, "pay_floor"], { minutes: 2 }), now: NOW });
    expect(withPay).toEqual({ state: "knowing", at: (READY_AT * 4) / 7 });
  });

  it("is ready with all seven saved, the mark short of step 2", () => {
    const view = assistantView({ state: setupStateFixture(ANSWERS, { minutes: 0 }), now: NOW });
    expect(view).toEqual({ state: "ready", at: READY_AT });
    expect(READY_AT).toBeLessThan(1);
  });

  it("waits in the chat once answers are saved and no call came for ten minutes, ready or not", () => {
    expect(assistantView({ state: setupStateFixture(DECIDING, { minutes: 11 }), now: NOW }))
      .toEqual({ state: "quiet", at: (READY_AT * 3) / 7 });
    expect(assistantView({ state: setupStateFixture(ANSWERS, { minutes: 11 }), now: NOW }).state).toBe("quiet");
    expect(assistantView({ state: setupStateFixture(DECIDING, { minutes: null }), now: NOW }).state).toBe("quiet");
  });

  it("never moves the mark back, as when an answer is taken back", () => {
    const view = assistantView({ state: setupStateFixture(["track"], { minutes: 1 }), now: NOW, previous: linePosition(3) });
    expect(view).toEqual({ state: "knowing", at: linePosition(3) });
  });

  it("counts saved answers in its own order, whatever order the engine sent", () => {
    const shuffled = { ...setupStateFixture(DECIDING, { minutes: 1 }), saved: ["places", "track", "level"] };
    expect(assistantView({ state: shuffled, now: NOW })).toEqual({ state: "knowing", at: linePosition(3) });
  });

  it("is finished once the Board has filters, whatever is saved", () => {
    expect(assistantView({ state: setupStateFixture(DECIDING, { minutes: 1, state: "finished" }), now: NOW }))
      .toEqual({ state: "finished" });
  });

  it("reads an unreadable call time as no call", () => {
    const state = { ...setupStateFixture(DECIDING), last_call: { host: "codex", at: "not a time" } };
    expect(assistantView({ state, now: NOW }).state).toBe("quiet");
  });
});

describe("the field thins as answers land", () => {
  it("dims nothing before an answer and most, not all, at ready", () => {
    expect(thinnedDots(0, 180)).toBe(0);
    expect(thinnedDots(3, 180)).toBeGreaterThan(thinnedDots(2, 180));
    const ready = thinnedDots(7, 180);
    expect(ready).toBe(Math.round(180 * THINNED_AT_READY));
    expect(ready).toBeGreaterThan(90);
    expect(ready).toBeLessThan(180);
    expect(thinnedDots(9, 180)).toBe(ready);
  });

  it("dims every dot once, scattered, never a run of neighbours", () => {
    const order = thinningOrder(180);
    expect(new Set(order).size).toBe(180);
    const first = order.slice(0, thinnedDots(1, 180));
    const neighbours = first.filter((dot, i) => i > 0 && Math.abs(dot - first[i - 1]) === 1);
    expect(neighbours).toEqual([]);
  });

  it("leaves the light a dot that is not dim, nearer the radar with each answer, clear of the words above", () => {
    const places = Array.from({ length: ANSWERS.length + 1 }, (_, saved) => lightDot(saved));
    places.forEach((dot, saved) => {
      expect(thinningOrder(FIELD_DOTS).slice(0, thinnedDots(saved, FIELD_DOTS)), `${saved} saved`).not.toContain(dot);
      expect(dot).toBeGreaterThanOrEqual(3 * 20);
      expect(dot).toBeLessThan(FIELD_DOTS);
      if (saved > 0) expect(dot % 20).toBeGreaterThan(places[saved - 1] % 20);
    });
  });
});

describe("the walk by hand carries on from the assistant's answers", () => {
  it("opens on the first step the saved answers leave open", () => {
    expect(firstOpenStep([])).toBe("accountable");
    expect(firstOpenStep(["track", "places"])).toBe("level");
    expect(firstOpenStep(DECIDING)).toBe("roles");
    expect(firstOpenStep(["track", "level", "places", "discipline", "world"])).toBe("summary");
    expect(firstOpenStep(["track", "level", "places", "discipline", "world", "pay_floor"])).toBe("companies");
  });

  it("counts the steps left from that one", () => {
    expect(stepsLeft([])).toBe(7);
    expect(stepsLeft(DECIDING)).toBe(4);
    expect(stepsLeft(ANSWERS)).toBe(1);
  });

  const catalog = scopeCatalogFixture({
    categories: [{ slug: "engineering", groups: [{ slug: "engineering_management" }, { slug: "software_engineering" }, { slug: "product_management" }] }] as never,
    domains: [{ slug: "fintech" }, { slug: "health" }] as never,
  });

  it("writes the walk's answers in its own form", () => {
    const state = setupStateFixture([...DECIDING, "discipline", "world", "pay_floor", "companies"], {
      draft: {
        track: ["management", "product_program"],
        level: { now: "director_plus", aim: "vp_plus" },
        places: { include: ["city_2643743", "remote_uk"], exclude: ["city_2643123"] },
        discipline: ["engineering_management"],
        world: { include: [], exclude: ["health"] },
        pay_floor: { amount: 140_000, currency: "GBP" },
        company_set: "listed",
      },
    });
    const stash = handOff(state, catalog);
    const draft = stash.draft!;
    // Management files engineering management; product files none of the
    // named families, so it keeps every role of its kind.
    expect(draft.answers).toEqual(new Map<string, unknown>([
      ["management", new Set(["engineering_management"])], ["product_program", "any"],
    ]));
    expect([...draft.tracks]).toEqual(["management", "product_program"]);
    expect([...draft.locations]).toEqual(["city_2643743", "remote_uk"]);
    expect([...draft.excepted]).toEqual(["city_2643123"]);
    expect([draft.experienceStage, draft.targetStage]).toEqual(["director_plus", "vp_plus"]);
    // No world named: every world, minus the one ruled out.
    expect([...draft.domains]).toEqual(["fintech", "health"]);
    expect([...draft.excluded]).toEqual(["health"]);
    expect(stash.floor).toEqual({ amount: 140_000, currency: "GBP" });
    expect(stash.companies).toBe("listed");
  });

  it("leaves what the assistant did not save as a blank walk has it", () => {
    const stash = handOff(setupStateFixture(["track"], { draft: { track: ["technical"] } }), catalog);
    const draft = stash.draft!;
    expect(draft.answers).toEqual(new Map([["technical", "any"]]));
    expect(draft.locations.size).toBe(0);
    expect([draft.experienceStage, draft.targetStage]).toEqual([null, null]);
    expect([...draft.domains]).toEqual(["fintech", "health"]);
    expect(stash.floor).toBeUndefined();
    expect(stash.companies).toBeUndefined();
  });

  it("hands a declined pay number over as no floor, and the curated set by its walk name", () => {
    const stash = handOff(setupStateFixture(["pay_floor", "companies"], {
      draft: { pay_floor: { amount: null, currency: null }, company_set: "well_known" },
    }), catalog);
    expect(stash.floor).toBeNull();
    expect(stash.companies).toBe("curated");
    expect(stash.draft!.answers).toBeNull();
  });

  it("names a world wanted and a world ruled out on lines of their own, not joined into one sentence", () => {
    const state = setupStateFixture(["world"], { draft: { world: { include: ["fintech"], exclude: ["health"] } } });
    const wider = scopeCatalogFixture({ ...catalog, domains: [{ slug: "fintech" }, { slug: "health" }, { slug: "climate" }] as never });
    const rows = radarValues(state, wider).subjects!.split("\n");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatch(/fintech/i);
    expect(rows[0]).not.toMatch(/health/i);
    expect(rows[1]).toMatch(/health/i);
    expect(rows[1]).not.toMatch(/fintech/i);
  });

  it("drops a track the walk does not know rather than inventing an answer for it", () => {
    const stash = handOff(setupStateFixture(["track"], { draft: { track: ["astronaut"] } }), catalog);
    expect(stash.draft!.answers!.size).toBe(0);
  });
});

describe("doorsView", () => {
  it("gives both doors their time while nothing is saved", () => {
    expect(doorsView(setupStateFixture())).toEqual({ assistant: { fact: "time" }, hand: { fact: "time" } });
    expect(doorsView(null)).toEqual({ assistant: { fact: "time" }, hand: { fact: "time" } });
  });

  it("keeps the assistant door open and says what it needs when no assistant is found", () => {
    expect(doorsView(setupStateFixture([], { found: [] })).assistant).toEqual({ fact: "needs" });
  });

  it("says on both doors what is saved once setup is under way", () => {
    expect(doorsView(setupStateFixture(DECIDING, { minutes: 30, host: "codex" }))).toEqual({
      assistant: { fact: "saved", saved: 3, host: "codex" },
      hand: { fact: "left", saved: 3, left: 4 },
    });
  });

  it("says saved answers even where no assistant is found any more", () => {
    expect(doorsView(setupStateFixture(DECIDING, { found: [] })).assistant.fact).toBe("saved");
  });
});
