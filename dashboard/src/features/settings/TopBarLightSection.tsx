import { useState } from "react";
import {
  settingsSaveFailed,
  settingsTopBarLightDescription,
  settingsTopBarLightLabel,
  settingsTopBarLightReduced,
  settingsTopBarTitle,
} from "../../copy/gen/settings";
import { lightCorner, lightPlays, lightStill } from "../../copy/gen/light";
import { usePrefersReducedMotion } from "../../hooks/reducedMotion";
import { chooseTopBarLight, useTopBarLight, type TopBarLightChoice } from "../../hooks/topBarLight";
import { Card, CardMessage, CardRow } from "../../ui/Card";
import { Segmented } from "../../ui";

/* Settings > Preferences > Top bar: the choice a right click on the light offers, where a keyboard
   reaches it. */
export function TopBarLightSection() {
  const choice = useTopBarLight();
  const reduced = usePrefersReducedMotion();
  const [failed, setFailed] = useState(false);
  const save = async (next: TopBarLightChoice) => {
    setFailed(false);
    if (!(await chooseTopBarLight(next))) setFailed(true);
  };
  return (
    <Card title={settingsTopBarTitle()}>
      <CardRow
        title={settingsTopBarLightLabel()}
        description={reduced ? settingsTopBarLightReduced() : settingsTopBarLightDescription()}
        trailing={
          <Segmented
            label={settingsTopBarLightLabel()}
            value={choice}
            onChange={(next) => void save(next)}
            options={[
              { value: "plays", label: lightPlays() },
              { value: "still", label: lightStill() },
              { value: "corner", label: lightCorner() },
            ]}
          />
        }
      />
      {failed && <CardMessage role="alert">{settingsSaveFailed()}</CardMessage>}
    </Card>
  );
}
