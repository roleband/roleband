import { useState } from "react";
import { setViewChoice, useViewChoiceFlag } from "../../hooks/viewChoices";
import { STAGE_LABEL } from "../../copy/vocabulary";
import {
  settingsPipelineTitle,
  settingsSaveFailed,
  settingsTailorStepDescription,
  settingsTailorStepLabel,
} from "../../copy/gen/settings";
import { Card, CardMessage, CardRow } from "../../ui/Card";
import { Switch } from "../../ui";

/** The view choice the pursuit writes read: a role reaching Researching or
 *  Networking for the first time gets the Tailor your CV step while it is on. */
const CHOICE = "pipeline.tailor-cv-step";

/* Settings > Preferences > Pipeline: whether each role gets the Tailor your CV
   next step. On until the person turns it off; saved as one of their view
   choices, so every browser and the engine read the same answer. A save that
   failed says so: the switch shows the change, which the engine does not read. */
export function TailorStepSection() {
  const on = useViewChoiceFlag(CHOICE, true);
  const [failed, setFailed] = useState(false);
  const save = async (next: boolean) => {
    setFailed(false);
    if (!(await setViewChoice(CHOICE, next))) setFailed(true);
  };
  return (
    <Card title={settingsPipelineTitle()}>
      <CardRow
        title={settingsTailorStepLabel()}
        description={settingsTailorStepDescription({ researching: STAGE_LABEL.researching, networking: STAGE_LABEL.networking })}
        trailing={<Switch checked={on} label={settingsTailorStepLabel()} onChange={(next) => void save(next)} />}
      />
      {failed && <CardMessage role="alert">{settingsSaveFailed()}</CardMessage>}
    </Card>
  );
}
