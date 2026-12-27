import { describe, expect, it } from "vitest";
import type { SystemStatus } from "../../api";
import { statusFixture } from "../../test/fixtures";
import { moodOf } from "./TopBarLight";

const quiet: SystemStatus = { ...statusFixture, running: false, launcher: null, jobs: [], scheduler: { ...statusFixture.scheduler, held_all: false } };
const held = (kind: "attention" | "waiting"): SystemStatus["launcher"] =>
  ({ status: { hold: { kind, reason: "waiting_for_mains" } } }) as unknown as SystemStatus["launcher"];

describe("what the scan says of the light", () => {
  it("is nothing before the status is known, and play when nothing goes on", () => {
    expect(moodOf(null, false)).toBeNull();
    expect(moodOf(quiet, false)).toBe("free");
  });

  it("ranks what needs the person over a scan that runs, and that over what waits", () => {
    expect(moodOf({ ...quiet, running: true, launcher: held("attention") }, false)).toBe("needs");
    expect(moodOf({ ...quiet, running: true, launcher: held("waiting") }, false)).toBe("works");
    expect(moodOf({ ...quiet, launcher: held("waiting") }, false)).toBe("waits");
    expect(moodOf(quiet, true)).toBe("works");
    expect(moodOf({ ...quiet, scheduler: { ...quiet.scheduler, held_all: true } }, false)).toBe("waits");
  });
});
