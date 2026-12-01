import { actionInk } from "./states/action-ink";
import { companies } from "./states/companies";
import { compare } from "./states/compare";
import { diagnostics } from "./states/diagnostics";
import { forms } from "./states/forms";
import { intelligence } from "./states/intelligence";
import { intelligenceErrors } from "./states/intelligence-errors";
import { jobDetail } from "./states/job-detail";
import { notifications } from "./states/notifications";
import { pipeline } from "./states/pipeline";
import { profile } from "./states/profile";
import { radar } from "./states/radar";
import { review } from "./states/review";
import { schedule } from "./states/schedule";
import { settingsCompanies } from "./states/settings-companies";
import type { MoveProofState } from "./states/state";
import { statistics } from "./states/statistics";
import { walk } from "./states/walk";

export type { MoveProofState } from "./states/state";

/** The state sets the capture knows, by name (`--states review`). Each set
 *  lives in its own file under `states/`; a new set adds its file and one line
 *  in each list here, kept in alphabetical order. */
export const STATE_SETS: Record<string, MoveProofState[]> = {
  "action-ink": actionInk,
  companies,
  compare,
  diagnostics,
  forms,
  intelligence,
  "intelligence-errors": intelligenceErrors,
  "job-detail": jobDetail,
  notifications,
  pipeline,
  profile,
  radar,
  review,
  schedule,
  "settings-companies": settingsCompanies,
  statistics,
  walk,
};
