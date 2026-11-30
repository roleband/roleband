import { companies } from "./states/companies";
import { intelligence } from "./states/intelligence";
import { profile } from "./states/profile";
import { radar } from "./states/radar";
import { review } from "./states/review";
import { schedule } from "./states/schedule";
import type { MoveProofState } from "./states/state";
import { statistics } from "./states/statistics";
import { walk } from "./states/walk";

export type { MoveProofState } from "./states/state";

/** The state sets the capture knows, by name (`--states review`). Each set
 *  lives in its own file under `states/`; a new set adds its file and one line
 *  in each list here, kept in alphabetical order. */
export const STATE_SETS: Record<string, MoveProofState[]> = {
  companies,
  intelligence,
  profile,
  radar,
  review,
  schedule,
  statistics,
  walk,
};
