import { setViewChoice, useViewChoiceFlag } from "../../hooks/viewChoices";
import { STAGE_LABEL } from "../../copy/vocabulary";
import { settingsPipelineTitle, settingsTailorStepDescription, settingsTailorStepLabel } from "../../copy/gen/settings";
import { Card, CardRow } from "../../ui/Card";
import { Switch } from "../../ui";

/** The view choice the pursuit writes read: a role reaching Researching or
 *  Networking for the first time gets the Tailor your CV step while it is on. */
const CHOICE = "pipeline.tailor-cv-step";

/* Settings > Preferences > Pipeline: whether each role gets the Tailor your CV
   next step. On until the person turns it off; saved as one of their view
   choices, so every browser and the engine read the same answer. */
export function TailorStepSection() {
  const on = useViewChoiceFlag(CHOICE, true);
  return (
    <Card title={settingsPipelineTitle()}>
      <CardRow
        title={settingsTailorStepLabel()}
        description={settingsTailorStepDescription({ stage: STAGE_LABEL.researching })}
        trailing={
          <Switch checked={on} label={settingsTailorStepLabel()} onChange={(next) => void setViewChoice(CHOICE, next)} />
        }
      />
    </Card>
  );
}
