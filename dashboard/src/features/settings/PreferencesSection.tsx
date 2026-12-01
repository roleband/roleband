import { LanguageSection } from "./LanguageSection";
import { TailorStepSection } from "./TailorStepSection";

/* Settings > Preferences: language and region, and how roles in the pipeline
   are set up. What the side bar lists is chosen on the Features page. */
export function PreferencesSection() {
  return (
    <>
      <LanguageSection />
      <TailorStepSection />
    </>
  );
}
