import type { FirstSetupState, PayFloor, ScopeCatalog } from "../../../api";
import { INCLUDE_UNSTATED_LEVEL_DEFAULT } from "../scopeCells";
import type { ScopeSelection } from "../scopeDraftModel";
import type { SetupStash } from "../setupStash";
import { domainName, roleName } from "../../../copy/vocab";
import { ROLE_QUESTIONS, isTrackSlug, linesFrom, namedThenCounted, projectAnswers, rowsPicked, tunedFor, type AnswerRoles, type Answers } from "../walk/walkModel";
import type { StepId } from "../walk/walkSteps";
import { FUNNEL } from "./setupView";

/* The assistant's answers handed to the walk by hand: the person chose By
   hand after their assistant saved some, so the walk carries on from them
   rather than asking again. The walk keeps its answers for the tab in the
   setup stash (../setupStash), so the hand-off writes them there in the
   stash's own form, and the walk reads them as if they were its own.

   Each answer the assistant left open stays as a blank walk has it: no
   tracks, no level, no places, every role of each kind, every world. */

/** The companies step's choice for each set the assistant saved. */
const COMPANIES: Record<string, string> = { well_known: "curated", listed: "listed", everything: "everything" };

export function handOff(state: FirstSetupState, catalog: ScopeCatalog): SetupStash {
  const draft = state.draft;
  const allFamilies = catalog.categories.flatMap((category) => category.groups.map((group) => group.slug));
  const families = new Set(draft.discipline ?? []);
  // Each kind keeps the families the discipline names that it files, and
  // every role of it when it files none of them, as the assistant's start
  // writes the Board.
  const answers = new Map<string, AnswerRoles>();
  for (const track of draft.track ?? []) {
    if (!isTrackSlug(track)) continue;
    const filed = new Set(ROLE_QUESTIONS[track].rows.flatMap((row) => row.families));
    const own = [...families].filter((family) => filed.has(family));
    answers.set(track, own.length > 0 ? new Set(own) : "any");
  }
  const projected = projectAnswers(answers, allFamilies);
  const selection: ScopeSelection = {
    roles: new Set(draft.track ? projected.roles : []),
    bands: new Set(),
    tracks: new Set(projected.tracks),
    locations: new Set(draft.places?.include ?? []),
    excepted: new Set(draft.places?.exclude ?? []),
    domains: new Set(draft.world && draft.world.include.length > 0
      ? draft.world.include
      : catalog.domains.map((domain) => domain.slug)),
    excluded: new Set(draft.world?.exclude ?? []),
    answers: draft.track ? answers : null,
    includeUnstatedLevel: INCLUDE_UNSTATED_LEVEL_DEFAULT,
    experienceStage: draft.level?.now ?? null,
    targetStage: draft.level?.aim ?? null,
  };
  const stash: SetupStash = { draft: selection };
  const pay = draft.pay_floor;
  if (pay) stash.floor = pay.amount !== null && pay.currency ? ({ amount: pay.amount, currency: pay.currency } satisfies PayFloor) : null;
  const companies = draft.company_set ? COMPANIES[draft.company_set] : undefined;
  if (companies) stash.companies = companies;
  // Only the ones still to follow: one followed already needs nothing at Start.
  if (draft.named) {
    stash.named = draft.named
      .filter((company) => !company.followed)
      .map(({ slug, name, walled, directed }) => ({ slug, name, walled, directed }));
  }
  return stash;
}

/** The cities the draft names, for the catalog read that prices them. */
export function draftCities(state: FirstSetupState): string[] {
  const places = state.draft.places;
  return [...(places?.include ?? []), ...(places?.exclude ?? [])].filter((slug) => slug.startsWith("city_"));
}

/** What each funnel level's tip says for an answer the assistant saved, in
 *  the words the walk's Summary uses for it. A level not saved says nothing. */
export function radarValues(state: FirstSetupState, catalog: ScopeCatalog): Partial<Record<StepId, string>> {
  const selection = handOff(state, catalog).draft!;
  const lines = linesFrom(catalog.domains.map((domain) => domain.slug), selection.domains, selection.excluded);
  const said = tunedFor({
    answers: selection.answers ?? new Map(),
    experience: selection.experienceStage,
    target: selection.targetStage,
    bands: selection.bands,
    levels: catalog.levels,
    locations: catalog.locations,
    places: selection.locations,
    excepted: selection.excepted,
  }, lines, domainName);
  const out: Partial<Record<StepId, string>> = {};
  for (const { step, answer } of FUNNEL) {
    if (!state.saved.includes(answer)) continue;
    out[step] = step === "subjects" ? said.subjects.join(", ")
      : step === "roles" ? rolesSaid(selection.answers, said.roles)
      : said[step];
  }
  return out;
}

/** The roles level's value. The walk ticks whole rows, but a discipline the
 *  assistant saved can be one family of a row ("Engineering Management" of
 *  Engineers), which the walk's phrase cannot name and would call any role.
 *  Then each family outside a whole row is named on its own. */
function rolesSaid(answers: Answers | null, phrase: string): string {
  const rows: string[] = [];
  const loose: string[] = [];
  for (const [track, roles] of answers ?? []) {
    if (roles === "any" || !isTrackSlug(track)) continue;
    const picked = rowsPicked(track, roles);
    const covered = new Set(picked.flatMap((row) => row.families));
    rows.push(...picked.map((row) => row.label));
    loose.push(...[...roles].filter((family) => !covered.has(family)).map(roleName));
  }
  return loose.length === 0 ? phrase : namedThenCounted([...new Set([...rows, ...loose])], "or");
}
