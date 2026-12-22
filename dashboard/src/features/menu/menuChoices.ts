import { MENU, type MenuEntry } from "../../navigation";
import {
  choiceOf,
  defaultArrangement,
  NEW_SEEN_CHOICE,
  newTagged,
  newUnseen,
  ORDER_CHOICE,
} from "../../hooks/sideBar";
import { changeViewChoice, setViewChoice, viewChoicesNow } from "../../hooks/viewChoices";

/* The writes only the Features page makes. The side bar reads the same
 * choices through `hooks/sideBar.ts`, which the app shell loads at startup;
 * these stay with the page's own chunk. */

/** Lists or unlists an entry. Shown at once; answers false when the save
 *  failed, and the change still holds on this page until it is reloaded. */
export function setListed(entry: MenuEntry, shown: boolean): Promise<boolean> {
  return setViewChoice(choiceOf(entry), shown);
}

/** Every choice the default menu sets: each switch at its default, and the
 *  order of a new install. */
function defaultMenuChoices(catalog: readonly MenuEntry[]): [string, unknown][] {
  return [
    ...catalog.map((entry): [string, unknown] => [choiceOf(entry), entry.shown]),
    [ORDER_CHOICE, defaultArrangement(catalog)],
  ];
}

/** Puts back the menu of a new install, and answers how to undo it: the
 *  choices the person had made, saved again. */
export async function restoreDefaultMenu(catalog: readonly MenuEntry[] = MENU): Promise<{ saved: boolean; undo: () => Promise<boolean> }> {
  const before = viewChoicesNow();
  const defaults = defaultMenuChoices(catalog);
  const made = defaults.filter(([name]) => before[name] !== undefined).map(([name]): [string, unknown] => [name, before[name]]);
  const saved = (await Promise.all(defaults.map(([name, value]) => setViewChoice(name, value)))).every(Boolean);
  const undo = async () => (await Promise.all(made.map(([name, value]) => setViewChoice(name, value)))).every(Boolean);
  return { saved, undo };
}

/** The person opened the Features page, where every new entry is marked. */
export function markNewSeen(catalog: readonly MenuEntry[] = MENU): void {
  const choices = viewChoicesNow();
  if (!newUnseen(choices, catalog)) return;
  const seen = newTagged(choices, catalog);
  void changeViewChoice(NEW_SEEN_CHOICE, (stored) => {
    const before = Array.isArray(stored) ? stored.filter((id): id is string => typeof id === "string") : [];
    return [...new Set([...before, ...seen])];
  });
}
