import { LanguageSection } from "./LanguageSection";
import { TailorStepSection } from "./TailorStepSection";
import { TopBarLightSection } from "./TopBarLightSection";

/* Settings > Preferences: language and region, how roles in the pipeline
   are set up, and the light in the top bar. What the side bar lists is chosen on the Features page. */
export function PreferencesSection() {
  return (
    <>
      <LanguageSection />
      <TailorStepSection />
      <TopBarLightSection />
    </>
  );
}
