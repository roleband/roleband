import { describe, expect, it } from "vitest";
import type { AgentAccessState, PicksState } from "../../api";
import { agentAccessFixture, picksSetupFixture } from "../../test/fixtures";
import { ANSWERS_END, READING_END, latestCaller, linePosition, setupView } from "./setupProgress";

const NOW = Date.parse("2026-12-03T12:00:00Z");
const ago = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();

/** The apps as access reads them, each named one last calling `minutes` ago. */
function apps(calls: Partial<Record<"claude-code" | "codex" | "other", number>> = {}): AgentAccessState["apps"] {
  return agentAccessFixture.apps.map((app) => {
    const minutes = calls[app.app];
    return { ...app, last_call_at: minutes === undefined ? null : ago(minutes) };
  });
}

const fresh = (lastCall: number | null = null) =>
  picksSetupFixture("background", { started: false, lastCallAt: lastCall === null ? null : ago(lastCall) });
const at = (next: PicksState["setup"]["next_step"], options: Parameters<typeof picksSetupFixture>[1] = {}) =>
  picksSetupFixture(next, { started: true, ...options });
/** The nine stages that save answers, from the background to the brief said back. */
const ANSWERS = 9;

describe("setupView before anything is saved", () => {
  it("shows the first screen while no assistant is at Top picks", () => {
    expect(setupView({ setup: fresh(), apps: apps(), reading: null, now: NOW })).toEqual({ state: "first" });
  });

  it("starts with the mark at the start of the line once an assistant calls Top picks", () => {
    expect(setupView({ setup: fresh(1), apps: apps({ "claude-code": 1 }), reading: null, now: NOW }))
      .toEqual({ state: "starting", at: 0 });
  });

  it("is not started by an assistant's call for other work", () => {
    expect(setupView({ setup: fresh(), apps: apps({ "claude-code": 1, codex: 0 }), reading: null, now: NOW }))
      .toEqual({ state: "first" });
  });

  it("falls back to the first screen once the Top picks call is older than the live window", () => {
    expect(setupView({ setup: fresh(11), apps: apps({ "claude-code": 11 }), reading: null, now: NOW }))
      .toEqual({ state: "first" });
    expect(setupView({ setup: fresh(9), apps: apps({ "claude-code": 9 }), reading: null, now: NOW }).state)
      .toBe("starting");
  });
});

describe("setupView while setup goes on", () => {
  it("is getting to know the person while an assistant called in the last ten minutes", () => {
    expect(setupView({ setup: at("rules"), apps: apps({ codex: 9 }), reading: null, now: NOW }))
      .toEqual({ state: "knowing", at: (ANSWERS_END * 3) / ANSWERS });
  });

  it("goes quiet when no assistant has called for more than ten minutes, keeping the mark where it was", () => {
    const live = setupView({ setup: at("rules"), apps: apps({ codex: 9 }), reading: null, now: NOW });
    const quiet = setupView({ setup: at("rules"), apps: apps({ codex: 11 }), reading: null, now: NOW });
    expect(quiet).toEqual({ state: "quiet", at: live.state === "knowing" ? live.at : -1 });
  });

  it("counts any assistant's recent call as live, not only the one that called first", () => {
    expect(setupView({ setup: at("bar"), apps: apps({ "claude-code": 40, other: 2 }), reading: null, now: NOW }).state)
      .toBe("knowing");
  });

  it("counts the assistant as live until access is first read", () => {
    expect(setupView({ setup: at("bar"), apps: null, reading: null, now: NOW }).state).toBe("knowing");
  });

  it("reads the open run: the count and the mark between the answers' end and step 2", () => {
    const view = setupView({ setup: at("trial"), apps: apps({ "claude-code": 0 }), reading: { read: 21, total: 50, picks: 3 }, now: NOW });
    expect(view).toEqual({
      state: "reading", read: 21, total: 50, picks: 3, at: ANSWERS_END + ((READING_END - ANSWERS_END) * 21) / 50,
    });
  });

  it("shows no reading without an open run, or for a run handed nothing", () => {
    expect(setupView({ setup: at("trial"), apps: apps({ "claude-code": 0 }), reading: null, now: NOW }))
      .toEqual({ state: "knowing", at: ANSWERS_END });
    expect(setupView({ setup: at("trial"), apps: apps({ "claude-code": 0 }), reading: { read: 0, total: 0, picks: 0 }, now: NOW }).state)
      .toBe("knowing");
  });

  it("goes quiet in the middle of a run when the assistant stops calling", () => {
    expect(setupView({ setup: at("trial"), apps: apps({ "claude-code": 12 }), reading: { read: 21, total: 50, picks: 0 }, now: NOW }).state)
      .toBe("quiet");
  });

  it("never moves the mark back on a later read", () => {
    const before = setupView({ setup: at("budget"), apps: apps({ codex: 0 }), reading: null, now: NOW });
    // The assistant saved a part again and the engine now names an earlier stage.
    const after = setupView({
      setup: at("rules"), apps: apps({ codex: 0 }), reading: null, now: NOW, previous: before.state === "knowing" ? before.at : 0,
    });
    expect(after).toEqual(before);
  });
});

describe("linePosition", () => {
  it("fills the first three quarters with the answers, one equal share each", () => {
    expect(linePosition(at("background"), null)).toBe(0);
    expect(linePosition(at("situation"), null)).toBeCloseTo(ANSWERS_END / ANSWERS);
    expect(linePosition(at("trial"), null)).toBe(ANSWERS_END);
  });

  it("puts a stage that waits for roles behind the mark only once setup is past it", () => {
    const deferred: PicksState["setup"]["next_step"][] = ["calibration", "trial"];
    const before = at("targets", { saved: ["background", "situation", "bar", "rules", "tradeoffs"], deferred });
    expect(linePosition(before, null)).toBeCloseTo((ANSWERS_END * 5) / ANSWERS);
    const past = at("budget", { saved: ["background", "situation", "bar", "rules", "tradeoffs", "targets"], deferred });
    expect(linePosition(past, null)).toBeCloseTo((ANSWERS_END * 7) / ANSWERS);
  });

  it("holds the mark short of step 2 once the trial is done or passed, so the end waits for the list", () => {
    expect(linePosition(at("routine"), null)).toBe(READING_END);
    const skipped = at("routine", {
      saved: ["background", "situation", "bar", "rules", "tradeoffs", "targets", "budget", "confirm"],
      deferred: ["calibration", "trial"],
    });
    expect(linePosition(skipped, null)).toBe(READING_END);
    expect(linePosition(at("trial"), { read: 50, total: 50, picks: 0 })).toBe(READING_END);
    expect(READING_END).toBeLessThan(1);
  });

  it("counts no more roles read than the run was handed", () => {
    expect(linePosition(at("trial"), { read: 80, total: 50, picks: 0 })).toBe(READING_END);
  });

  it("follows the engine's stages, not a fixed count of them", () => {
    const setup = at("bar");
    const fewer = { ...setup, steps: setup.steps.filter((step) => step.id !== "tradeoffs" && step.id !== "targets") };
    expect(linePosition(fewer, null)).toBeCloseTo((ANSWERS_END * 2) / (ANSWERS - 2));
  });
});

describe("latestCaller", () => {
  it("names the app whose call is newest, and none when no app has called", () => {
    expect(latestCaller(apps({ "claude-code": 30, codex: 2 }))).toBe("codex");
    expect(latestCaller(apps())).toBeNull();
  });
});
