import type { PayFloor } from "../../api";
import type { NamedCompany } from "../../routing/setupMode";
import type { ScopeSelection } from "./scopeDraftModel";
import type { AnswerRoles } from "./walk/walkModel";

/* First-run setup's answers, kept for the tab until Start saves them. Setup
   writes nothing to the server before Start, so a reload, or a phone browser
   discarding a background tab, would otherwise put the person back at step 1
   with every answer gone. In sessionStorage: it lives as long as the tab, a
   new launch starts blank, and nothing reaches the server before Start. A save
   forgets it; "Set up later" keeps it, so "Finish setting up" returns to the
   answers.

   What comes back is untrusted: a stored blob outlives the code that wrote it,
   so a part of another shape reads as nothing kept. Storage can always fail:
   a failed read is nothing kept, a failed write is dropped.

   Its own module, with no imports but types, so the test setup can clear it
   without loading the provider. */

const KEY = "roleband.setup.v1";

export interface SetupStash {
  draft?: ScopeSelection;
  /** The Summary's pay floor: null is "no floor", left out is untouched. */
  floor?: PayFloor | null;
  /** The companies step's choice. */
  companies?: string;
  /** The companies the person named to their assistant. */
  named?: NamedCompany[];
  /** The person changed the world in the walk: what it holds is their answer,
   *  every world included, and an assistant's earlier one never replaces it.
   *  The other answers need no mark: an empty kind of work, level or place is
   *  no answer, and the floor and the companies choice are kept as given. */
  worldGiven?: true;
}

const same = (a: ReadonlySet<string>, b: ReadonlySet<string>) => a.size === b.size && [...a].every((item) => b.has(item));

/** Whether the person changed the world between two drafts. An empty set of
 *  worlds is the blank draft before the catalog fills it, so filling it is no
 *  answer. */
export function worldChanged(before: ScopeSelection, after: ScopeSelection): boolean {
  return before.domains.size > 0 && (!same(before.domains, after.domains) || !same(before.excluded, after.excluded));
}

function storage(): Storage | null {
  try {
    // Reading the property itself throws when site data is blocked.
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

const strings = (value: unknown): string[] | null =>
  Array.isArray(value) && value.every((item) => typeof item === "string") ? value : null;
const stageOf = (value: unknown): string | null | undefined =>
  value === null ? null : typeof value === "string" ? value : undefined;

const SET_KEYS = ["roles", "bands", "tracks", "locations", "domains", "excluded", "excepted"] as const;

function encodeDraft(draft: ScopeSelection) {
  return {
    ...Object.fromEntries(SET_KEYS.map((key) => [key, [...draft[key]]])),
    answers: draft.answers === null
      ? null
      : [...draft.answers].map(([track, roles]) => [track, roles === "any" ? "any" : [...roles]]),
    includeUnstatedLevel: draft.includeUnstatedLevel,
    experienceStage: draft.experienceStage,
    targetStage: draft.targetStage,
  };
}

function decodeAnswers(value: unknown): Map<string, AnswerRoles> | null | undefined {
  if (value === null) return null;
  if (!Array.isArray(value)) return undefined;
  const answers = new Map<string, AnswerRoles>();
  for (const entry of value) {
    if (!Array.isArray(entry) || entry.length !== 2 || typeof entry[0] !== "string") return undefined;
    const roles = entry[1] === "any" ? "any" : strings(entry[1]);
    if (roles === null) return undefined;
    answers.set(entry[0], roles === "any" ? "any" : new Set(roles));
  }
  return answers;
}

function decodeDraft(value: unknown): ScopeSelection | undefined {
  if (!value || typeof value !== "object") return undefined;
  const stored = value as Record<string, unknown>;
  const sets: Partial<Record<(typeof SET_KEYS)[number], Set<string>>> = {};
  for (const key of SET_KEYS) {
    const list = strings(stored[key]);
    if (!list) return undefined;
    sets[key] = new Set(list);
  }
  const answers = decodeAnswers(stored.answers);
  const experienceStage = stageOf(stored.experienceStage);
  const targetStage = stageOf(stored.targetStage);
  if (answers === undefined || experienceStage === undefined || targetStage === undefined) return undefined;
  if (typeof stored.includeUnstatedLevel !== "boolean") return undefined;
  return {
    ...(sets as Record<(typeof SET_KEYS)[number], Set<string>>),
    answers,
    includeUnstatedLevel: stored.includeUnstatedLevel,
    experienceStage,
    targetStage,
  };
}

function decodeFloor(value: unknown): PayFloor | null | undefined {
  if (value === null) return null;
  if (!value || typeof value !== "object") return undefined;
  const { amount, currency } = value as Record<string, unknown>;
  return typeof amount === "number" && Number.isFinite(amount) && typeof currency === "string" ? { amount, currency } : undefined;
}

function decodeNamed(value: unknown): NamedCompany[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const named: NamedCompany[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") return undefined;
    const { slug, name, walled, directed } = item as Record<string, unknown>;
    if (typeof slug !== "string" || typeof name !== "string" || typeof walled !== "boolean" || typeof directed !== "boolean") {
      return undefined;
    }
    named.push({ slug, name, walled, directed });
  }
  return named;
}

function readRaw(): Record<string, unknown> {
  try {
    const raw = storage()?.getItem(KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed as Record<string, unknown> : {};
  } catch {
    return {};
  }
}

export function readSetupStash(): SetupStash {
  const raw = readRaw();
  const stash: SetupStash = {};
  const draft = decodeDraft(raw.draft);
  if (draft) stash.draft = draft;
  const floor = "floor" in raw ? decodeFloor(raw.floor) : undefined;
  if (floor !== undefined) stash.floor = floor;
  if (typeof raw.companies === "string") stash.companies = raw.companies;
  const named = decodeNamed(raw.named);
  if (named) stash.named = named;
  if (raw.worldGiven === true) stash.worldGiven = true;
  return stash;
}

/** Keeps the parts given, beside the ones already kept. */
export function keepSetupStash(part: SetupStash): void {
  try {
    const next = { ...readRaw() };
    if (part.draft) next.draft = encodeDraft(part.draft);
    if (part.floor !== undefined) next.floor = part.floor;
    if (part.companies !== undefined) next.companies = part.companies;
    if (part.named !== undefined) next.named = part.named;
    if (part.worldGiven) next.worldGiven = true;
    storage()?.setItem(KEY, JSON.stringify(next));
  } catch {
    /* Not kept: a reload starts setup over, as it did before. */
  }
}

export function forgetSetupStash(): void {
  try {
    storage()?.removeItem(KEY);
  } catch {
    /* Nothing to forget where nothing could be kept. */
  }
}
