import { expect } from "@playwright/test";
import { msg } from "../../../src/test/msg";
import { companies } from "./companies";
import { profile } from "./profile";
import { schedule } from "./schedule";
import type { MoveProofState } from "./state";

/* The labels that wear the action or muted ink beyond Job detail: the Radar
   guide's kicker (`features/scope/ScopeGuide`), the Suggested mark on a
   disputed field's choice (`features/company-profiles/FieldReview`), and the
   head over the Schedule's next scans, under the plan and with it off
   (`features/settings/ScheduleSection`). Each state is its own set's, waited
   on here for the label as well. */
const pick = (set: MoveProofState[], name: string) => set.find((state) => state.name === name)!;

export const actionInk: MoveProofState[] = [
  pick(profile, "profile-guide"),
  {
    ...pick(companies, "companies-profile-review"),
    ready: async (page) => {
      await pick(companies, "companies-profile-review").ready(page);
      await expect(page.getByText(msg("profiles-field-review-suggested"), { exact: true }).first()).toBeVisible();
    },
  },
  pick(schedule, "schedule-plan"),
  pick(schedule, "schedule-timers"),
];
