import { MENU, type MenuEntry, type MenuGroup } from "../navigation";
import { setViewChoice, useViewChoiceFlag, useViewChoices, viewChoicesNow } from "./viewChoices";

/* What the side bar lists and in what order: the person's view choices
 * (hooks/viewChoices), so the side bar is the same in any browser. Each entry
 * has a switch, `sidebar.<id>`, and the order of both groups is one choice,
 * `sidebar.order`. An entry the person has not answered for follows its own
 * default, and an entry the saved order does not name (one a later version
 * adds) stands at the end of its own group. */

type Choices = Record<string, unknown>;

export const ORDER_CHOICE = "sidebar.order";
/** The new entries whose mark the person has seen on the Features page. */
export const NEW_SEEN_CHOICE = "sidebar.new-seen";
/** The new entries the person has opened or switched since. */
export const NEW_OPENED_CHOICE = "sidebar.new-opened";

export const choiceOf = (entry: MenuEntry): string => `sidebar.${entry.id}`;

export function listed(entry: MenuEntry, choices: Choices): boolean {
  const saved = choices[choiceOf(entry)];
  return typeof saved === "boolean" ? saved : entry.shown;
}

/** Every entry's id in each group, listed or not, in the person's order. */
export interface Arrangement {
  top: string[];
  foot: string[];
}

export function defaultArrangement(catalog: readonly MenuEntry[] = MENU): Arrangement {
  return {
    top: catalog.filter((entry) => entry.group === "top").map((entry) => entry.id),
    foot: catalog.filter((entry) => entry.group === "foot").map((entry) => entry.id),
  };
}

const idList = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((one): one is string => typeof one === "string") : [];

/** The saved order, read the way the store reads it: an id it does not know is
 *  dropped, an id named twice stays where it is named first, and an id it
 *  does not name joins the end of its own group. */
export function arrangement(choices: Choices, catalog: readonly MenuEntry[] = MENU): Arrangement {
  const saved = choices[ORDER_CHOICE];
  if (saved == null || typeof saved !== "object") return defaultArrangement(catalog);
  const known = new Set(catalog.map((entry) => entry.id));
  const placed = new Set<string>();
  const take = (ids: string[]) =>
    ids.filter((id) => {
      if (!known.has(id) || placed.has(id)) return false;
      placed.add(id);
      return true;
    });
  const order = saved as Record<string, unknown>;
  const result: Arrangement = { top: take(idList(order.top)), foot: take(idList(order.foot)) };
  for (const entry of catalog) if (!placed.has(entry.id)) result[entry.group].push(entry.id);
  return result;
}

/** Moves one entry into `group`, before the entry `before`, or to the
 *  group's end when `before` is null. */
export function moveEntry(order: Arrangement, id: string, group: MenuGroup, before: string | null): Arrangement {
  const without = { top: order.top.filter((one) => one !== id), foot: order.foot.filter((one) => one !== id) };
  const list = without[group];
  const at = before == null ? -1 : list.indexOf(before);
  without[group] = at < 0 ? [...list, id] : [...list.slice(0, at), id, ...list.slice(at)];
  return without;
}

/** The entries the side bar lists, in each group, in the person's order. */
export function listedMenu(choices: Choices, catalog: readonly MenuEntry[] = MENU): Record<MenuGroup, MenuEntry[]> {
  const order = arrangement(choices, catalog);
  const byId = new Map(catalog.map((entry) => [entry.id, entry]));
  const pick = (ids: string[]) => ids.map((id) => byId.get(id)!).filter((entry) => listed(entry, choices));
  return { top: pick(order.top), foot: pick(order.foot) };
}

/** Whether the side bar lists nothing but Features. */
export function nothingListed(choices: Choices, catalog: readonly MenuEntry[] = MENU): boolean {
  return !catalog.some((entry) => listed(entry, choices));
}

/** The side bar as the person arranged it, kept current. */
export function useMenu(): Record<MenuGroup, MenuEntry[]> {
  return listedMenu(useViewChoices());
}

export function useArrangement(): Arrangement {
  return arrangement(useViewChoices());
}

export function saveArrangement(order: Arrangement): Promise<boolean> {
  return setViewChoice(ORDER_CHOICE, order);
}

/* The New mark. An entry a later version adds declares itself new
 * (`isNew`), and keeps its New tag on the Features page until the person
 * opens it or switches it. While the Features page has a new entry the
 * person has not seen there, the side bar's Features entry wears a dot. */

export function newTagged(choices: Choices, catalog: readonly MenuEntry[] = MENU): Set<string> {
  const opened = new Set(idList(choices[NEW_OPENED_CHOICE]));
  return new Set(catalog.filter((entry) => entry.isNew && !opened.has(entry.id)).map((entry) => entry.id));
}

export function newUnseen(choices: Choices, catalog: readonly MenuEntry[] = MENU): boolean {
  const seen = new Set(idList(choices[NEW_SEEN_CHOICE]));
  return [...newTagged(choices, catalog)].some((id) => !seen.has(id));
}

/** The person met this new entry: opened its place or switched it. */
export function markNewOpened(id: string, catalog: readonly MenuEntry[] = MENU): void {
  const choices = viewChoicesNow();
  if (!newTagged(choices, catalog).has(id)) return;
  void setViewChoice(NEW_OPENED_CHOICE, [...idList(choices[NEW_OPENED_CHOICE]), id]);
}

const EXPANDED_CHOICE = "sidebar.expanded";

/** Whether the side bar shows its labels, as the person last left it, in any
 *  browser. Collapsed until they open it. */
export function useSideBarExpanded(): [expanded: boolean, toggle: () => void] {
  const expanded = useViewChoiceFlag(EXPANDED_CHOICE, false);
  return [expanded, () => void setViewChoice(EXPANDED_CHOICE, !expanded)];
}
