// Where Top picks looks, as the Settings card edits it: a draft of the four
// filters the person can change, and the change it makes to the stored scope
// as values added and removed (`PATCH /api/picks/scope`, the same change the
// assistant makes with `picks.scope.patch`, decision 0037).
import type { PicksScopeChange, PicksScopeFilters } from "../../api";

/** The work modes a scope can name, in the engine's order (`WORK_MODES`).
 *  `unknown` is a posting that states none. */
export const WORK_MODES = ["onsite", "remote", "hybrid", "unknown"] as const;
/** The level a posting that states none passes as, beside a stated one. */
export const UNSTATED = "unstated";

export type Filter = "roles" | "levels" | "places" | "work_modes";

export interface ScopeDraft {
  /** Per kind held: null holds every family of it, those filed later too. */
  roles: ReadonlyMap<string, ReadonlySet<string> | null>;
  /** Level bands, with `unstated` when a role that states no level passes. */
  levels: ReadonlySet<string>;
  places: ReadonlySet<string>;
  /** Every mode, `unknown` included, when the scope admits any. */
  modes: ReadonlySet<string>;
}

export function draftOf(filters: PicksScopeFilters): ScopeDraft {
  return {
    roles: new Map(filters.roles.map((role) => [role.track, role.families ? new Set(role.families) : null])),
    levels: new Set(filters.levels),
    places: new Set(filters.places),
    modes: new Set(filters.work_modes ?? WORK_MODES),
  };
}

const sameSet = (a: ReadonlySet<string> | null, b: ReadonlySet<string> | null) =>
  a === b || (a !== null && b !== null && a.size === b.size && [...a].every((value) => b.has(value)));

const minus = (a: ReadonlySet<string>, b: ReadonlySet<string>) => [...a].filter((value) => !b.has(value)).sort();

type RoleChange = { track: string; families?: string[] };
const roleOf = (track: string, families: ReadonlySet<string> | null): RoleChange =>
  families === null ? { track } : { track, families: [...families].sort() };

/** The change from `filters` to `draft`, as the route takes it: only the
 *  lists that hold something. A kind whose families changed is removed and
 *  added back, since the engine applies every removal before any addition. */
export function changeOf(filters: PicksScopeFilters, draft: ScopeDraft): PicksScopeChange {
  const was = draftOf(filters);
  const change: PicksScopeChange = {};
  const addRoles: RoleChange[] = [];
  const removeRoles: RoleChange[] = [];
  for (const [track, families] of was.roles) {
    if (!draft.roles.has(track)) removeRoles.push({ track });
    else if (!sameSet(families, draft.roles.get(track) ?? null)) removeRoles.push({ track });
  }
  for (const [track, families] of draft.roles) {
    if (!was.roles.has(track) || !sameSet(was.roles.get(track) ?? null, families)) addRoles.push(roleOf(track, families));
  }
  if (addRoles.length) change.add_roles = addRoles;
  if (removeRoles.length) change.remove_roles = removeRoles;
  const put = (add: "add_levels" | "add_places" | "add_work_modes", remove: "remove_levels" | "remove_places" | "remove_work_modes",
    before: ReadonlySet<string>, after: ReadonlySet<string>) => {
    const added = minus(after, before);
    const removed = minus(before, after);
    if (added.length) change[add] = added;
    if (removed.length) change[remove] = removed;
  };
  put("add_levels", "remove_levels", was.levels, draft.levels);
  put("add_places", "remove_places", was.places, draft.places);
  put("add_work_modes", "remove_work_modes", was.modes, draft.modes);
  return change;
}

export const isEmptyChange = (change: PicksScopeChange) => Object.keys(change).length === 0;

/** The filters `draft` leaves with no value, which the engine refuses: a
 *  scope that reads no role. A role with no stated level passes only beside
 *  a stated level, so `unstated` alone leaves levels empty. */
export function emptied(draft: ScopeDraft): Filter[] {
  const out: Filter[] = [];
  if (draft.roles.size === 0) out.push("roles");
  if (![...draft.levels].some((level) => level !== UNSTATED)) out.push("levels");
  if (draft.places.size === 0) out.push("places");
  if (draft.modes.size === 0) out.push("work_modes");
  return out;
}

/** Whether `places` admits a role anywhere, as an assistant's "all" stores
 *  it: every region, country and metro (`named` lists them with the tracked
 *  cities, which they cover), and no excepted place left outside them. An
 *  excepted city stays out under every region, since the gate reads the
 *  nearest place first. */
export function holdsEveryPlace(
  places: ReadonlySet<string> | readonly string[],
  named: readonly { slug: string; kind: string }[],
  excepted: readonly string[],
): boolean {
  const held = new Set(places);
  const groups = named.filter((place) => place.kind !== "city");
  return groups.length > 0 && groups.every((place) => held.has(place.slug)) && excepted.every((place) => held.has(place));
}

/** `draft` with one value of a filter turned on or off. */
export function toggled(draft: ScopeDraft, filter: "levels" | "places" | "modes", value: string, on: boolean): ScopeDraft {
  const next = new Set(draft[filter]);
  if (on) next.add(value);
  else next.delete(value);
  return { ...draft, [filter]: next };
}

/** `draft` with a whole kind held (every family, those filed later too) or
 *  left out. */
export function withKind(draft: ScopeDraft, track: string, on: boolean): ScopeDraft {
  const roles = new Map(draft.roles);
  if (on) roles.set(track, null);
  else roles.delete(track);
  return { ...draft, roles };
}

/** `draft` with one family of a kind turned on or off. Off from a whole kind
 *  keeps every other family filed under it; the last family off leaves the
 *  kind out. */
export function withFamily(
  draft: ScopeDraft, track: string, filed: readonly string[], family: string, on: boolean,
): ScopeDraft {
  const roles = new Map(draft.roles);
  const held = roles.get(track);
  const families = new Set(held === undefined ? [] : held === null ? filed : held);
  if (on) families.add(family);
  else families.delete(family);
  if (families.size === 0) roles.delete(track);
  else roles.set(track, families);
  return { ...draft, roles };
}
