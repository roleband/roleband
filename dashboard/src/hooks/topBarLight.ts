import { setViewChoice, useViewChoices } from "./viewChoices";

/* What the light with his lantern does in the top bar: the person's choice, one of their view
 * choices, so it is the same in any browser. He plays until they say otherwise. */

export const TOP_BAR_LIGHT = ["plays", "still", "corner"] as const;
export type TopBarLightChoice = (typeof TOP_BAR_LIGHT)[number];

const TOP_BAR_LIGHT_CHOICE = "top-bar.light";

export function useTopBarLight(): TopBarLightChoice {
  const saved = useViewChoices()[TOP_BAR_LIGHT_CHOICE];
  return TOP_BAR_LIGHT.find((choice) => choice === saved) ?? "plays";
}

/** Answers false when the choice was not saved; it still holds until the page is loaded again. */
export const chooseTopBarLight = (choice: TopBarLightChoice): Promise<boolean> => setViewChoice(TOP_BAR_LIGHT_CHOICE, choice);
