import { intelligence } from "./intelligence";
import { intelligenceErrors } from "./intelligence-errors";
import { pipeline } from "./pipeline";
import type { MoveProofState } from "./state";

/* The dialog form's labels (`design/materials/register-material.css`): the
   interview form, whose Round and Format name rows of chips beside its field
   labels, and two other dialogs that wear the form, the ranking model switch
   and the assistant access dialog. */
const named = (set: MoveProofState[], name: string) => set.filter((state) => state.name === name);

export const forms: MoveProofState[] = [
  ...named(pipeline, "pipeline-interview-form"),
  ...named(intelligence, "intelligence-model-switch"),
  ...named(intelligenceErrors, "intelligence-errors-access-dialog"),
];
