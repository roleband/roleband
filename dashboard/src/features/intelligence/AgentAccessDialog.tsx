// What assistant apps may read and change, for the few who want less than
// everything. The card's switch is the one consent; these dialogs only narrow
// it: one for all apps, opened from the gear beside the switch, and one per
// app, opened from the gear on its card, which narrows further
// (docs/decisions/0033). Each choice is a column heading said once, and each
// row a radio group, so a choice is never repeated row after row. A click is
// stored at once, as Settings switches are, so the dialogs have no Save.
import { Fragment, useId, type ReactNode } from "react";
import type { AgentAccessChoices, AgentAccessState, AppAccessChoices } from "../../api";
import { Button, Dialog, Icon, InfoTip } from "../../ui";
import {
  aiAccessDialogAllAppsNote,
  aiAccessDialogAppChanges,
  aiAccessDialogAppData,
  aiAccessDialogAppTitle,
  aiAccessDialogHeldForAll,
  aiAccessDialogLockedCell,
  aiAccessDialogMatchAllApps,
  aiAccessDialogRevoke,
  aiAccessDialogRevokeNote,
  aiAccessDialogShared,
  aiAccessDialogAnyModel,
  aiAccessDialogCell,
  aiAccessDialogChanges,
  aiAccessDialogControllingCollection,
  aiAccessDialogData,
  aiAccessDialogKeepingFindings,
  aiAccessDialogKeepingFindingsNote,
  aiAccessDialogLocalOnly,
  aiAccessDialogLocalOnlyTip,
  aiAccessDialogMarketStatistics,
  aiAccessDialogNotShared,
  aiAccessDialogOff,
  aiAccessDialogOffer,
  aiAccessDialogOn,
  aiAccessDialogPostings,
  aiAccessDialogProfile,
  aiAccessDialogProfileNote,
  aiAccessDialogProgressAndNotes,
  aiAccessDialogProgressAndNotesNote,
  aiAccessDialogShareEverything,
  aiAccessDialogTitle,
  aiAccessDialogTrackingProgress,
  aiAccessDialogTuningTheRadar,
  aiAssistantsCardDone,
} from "../../copy/gen/ai";

export type Category = "public_posting" | "market_statistic" | "private_pursuit" | "offer" | "candidate";
export type CategoryChoice = "any_model" | "local_only" | "not_shared";
export type Group = "tracking_progress" | "keeping_findings" | "tuning_radar" | "controlling_collection";
export type GroupChoice = "on" | "off";
export type AppCategoryChoice = "shared" | "not_shared";
type AppState = AgentAccessState["apps"][number];

/** A row of a grid. Its `note` says what the name alone would not lead a
 *  person to expect it covers. */
interface Row<R extends string> {
  id: R;
  name: () => string;
  note?: () => string;
}

/** Every data category, in the order the engine declares them
 *  (`DataClass` in `backend/tracker/agents/operations/descriptor.py`). */
export const CATEGORIES: readonly Row<Category>[] = [
  { id: "public_posting", name: aiAccessDialogPostings },
  { id: "market_statistic", name: aiAccessDialogMarketStatistics },
  { id: "private_pursuit", name: aiAccessDialogProgressAndNotes, note: aiAccessDialogProgressAndNotesNote },
  { id: "offer", name: aiAccessDialogOffer },
  { id: "candidate", name: aiAccessDialogProfile, note: aiAccessDialogProfileNote },
];

/** Every action group, in the engine's order (`ActionGroup`). */
export const GROUPS: readonly Row<Group>[] = [
  { id: "tracking_progress", name: aiAccessDialogTrackingProgress },
  { id: "keeping_findings", name: aiAccessDialogKeepingFindings, note: aiAccessDialogKeepingFindingsNote },
  { id: "tuning_radar", name: aiAccessDialogTuningTheRadar },
  { id: "controlling_collection", name: aiAccessDialogControllingCollection },
];

const CATEGORY_CHOICES: readonly { id: CategoryChoice; name: () => string; tip?: () => string }[] = [
  { id: "any_model", name: aiAccessDialogAnyModel },
  { id: "local_only", name: aiAccessDialogLocalOnly, tip: aiAccessDialogLocalOnlyTip },
  { id: "not_shared", name: aiAccessDialogNotShared },
];

const APP_CATEGORY_CHOICES: readonly { id: AppCategoryChoice; name: () => string }[] = [
  { id: "shared", name: aiAccessDialogShared },
  { id: "not_shared", name: aiAccessDialogNotShared },
];

const GROUP_CHOICES: readonly { id: GroupChoice; name: () => string }[] = [
  { id: "on", name: aiAccessDialogOn },
  { id: "off", name: aiAccessDialogOff },
];

/** Both grids have this many choice columns, the shorter padded on the right,
 *  so their first choices share a column and the row lines run the same length. */
const COLUMNS = Math.max(CATEGORY_CHOICES.length, GROUP_CHOICES.length);

/** What the engine reads a missing choice as: open. */
const SHARED: CategoryChoice = "any_model";
const ALLOWED: GroupChoice = "on";

/** A category's choice, or a group's, as the engine reads it. */
export const categoryChoice = (state: AgentAccessState, id: Category): CategoryChoice =>
  state.categories[id] ?? SHARED;
export const groupChoice = (state: AgentAccessState, id: Group): GroupChoice =>
  state.groups[id] ?? ALLOWED;

/** Whether all apps are kept from a category or a group, which no app's own
 *  choice can open. Only a category shared with any AI model reaches an app:
 *  local AI only is not shared with apps outside this computer. */
const categoryLocked = (state: AgentAccessState, id: Category): boolean =>
  categoryChoice(state, id) !== "any_model";
export const groupLocked = (state: AgentAccessState, id: Group): boolean => groupChoice(state, id) === "off";

/** One app's own choice for a category or a group, as the engine reads it. */
const appCategoryChoice = (app: AppState | undefined, id: Category): AppCategoryChoice =>
  app?.categories[id] ?? "shared";
const appGroupChoice = (app: AppState | undefined, id: Group): GroupChoice => app?.groups[id] ?? ALLOWED;

/** What one app holds back beyond what all apps hold back: the categories and
 *  groups its own choices close while all apps still get them. */
export function appHeldBack(state: AgentAccessState, app: AppState | undefined) {
  return {
    categories: CATEGORIES.filter((c) => !categoryLocked(state, c.id) && appCategoryChoice(app, c.id) === "not_shared"),
    groups: GROUPS.filter((g) => !groupLocked(state, g.id) && appGroupChoice(app, g.id) === "off"),
  };
}

/** Whether every category is shared with any model and every group is on. */
function everythingOpen(state: AgentAccessState): boolean {
  return (
    CATEGORIES.every((c) => categoryChoice(state, c.id) === "any_model") &&
    GROUPS.every((g) => groupChoice(state, g.id) === "on")
  );
}

const OPEN: AgentAccessChoices = {
  categories: Object.fromEntries(CATEGORIES.map((c) => [c.id, "any_model"])) as Record<Category, CategoryChoice>,
  groups: Object.fromEntries(GROUPS.map((g) => [g.id, "on"])) as Record<Group, GroupChoice>,
};

const MATCH: AppAccessChoices = {
  categories: Object.fromEntries(CATEGORIES.map((c) => [c.id, "shared"])) as Record<Category, AppCategoryChoice>,
  groups: OPEN.groups,
};

/** The gear beside the switch: what every app gets. */
export function AgentAccessDialog({
  state,
  saving,
  error,
  onChange,
  onClose,
}: {
  state: AgentAccessState;
  saving: boolean;
  error: string | null;
  onChange: (choices: AgentAccessChoices) => void;
  onClose: () => void;
}) {
  const setCategory = (id: Category, choice: CategoryChoice) =>
    onChange({ categories: { [id]: choice } });
  const setGroup = (id: Group, choice: GroupChoice) => onChange({ groups: { [id]: choice } });

  return (
    <Dialog isOpen onClose={onClose} label={aiAccessDialogTitle()} width={720} className="app-overlay">
      <div className="ledger-form intel-access">
        <div>
          <h3>{aiAccessDialogTitle()}</h3>
          <p className="intel-dialog-note">{aiAccessDialogAllAppsNote()}</p>
        </div>

        <ChoiceGrid
          span={COLUMNS}
          caption={aiAccessDialogData()}
          rows={CATEGORIES}
          choices={CATEGORY_CHOICES}
          value={(id) => categoryChoice(state, id)}
          onPick={setCategory}
          disabled={saving}
        />
        <ChoiceGrid
          span={COLUMNS}
          caption={aiAccessDialogChanges()}
          rows={GROUPS}
          choices={GROUP_CHOICES}
          value={(id) => groupChoice(state, id)}
          onPick={setGroup}
          disabled={saving}
        />

        {error && (
          <p className="ledger-form-error" role="alert">
            {error}
          </p>
        )}

        <div className="ledger-form-actions intel-access-actions">
          {!everythingOpen(state) && (
            <Button variant="link" disabled={saving} onClick={() => onChange(OPEN)}>
              {aiAccessDialogShareEverything()}
            </Button>
          )}
          <Button variant="primary" onClick={onClose}>
            {aiAssistantsCardDone()}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

/** The gear on an app's card: what that app gets, under what all apps get.
 *  It has no switch of its own: opening it says the person wants the app. A
 *  row all apps are kept from shows a lock where it would open, and its
 *  closed choice taken. */
export function AppAccessDialog({
  app,
  name,
  mark,
  state,
  saving,
  error,
  onChange,
  onRevoke,
  onClose,
}: {
  app: AppState["app"];
  name: string;
  mark: ReactNode;
  state: AgentAccessState;
  saving: boolean;
  error: string | null;
  onChange: (choices: AppAccessChoices) => void;
  /** Revokes the app's credentials; offered while one works or waits to be allowed. */
  onRevoke?: () => void;
  onClose: () => void;
}) {
  const own = state.apps.find((item) => item.app === app);
  const revocable = onRevoke != null && (own?.credential?.state === "active" || own?.credential?.state === "pending");
  const title = aiAccessDialogAppTitle({ app: name });
  const held = appHeldBack(state, own);
  const locks = CATEGORIES.some((c) => categoryLocked(state, c.id)) || GROUPS.some((g) => groupLocked(state, g.id));

  return (
    <Dialog isOpen onClose={onClose} label={title} width={720} className="app-overlay">
      <div className="ledger-form intel-access">
        <div className="intel-access-app-head">
          <span className="intel-tile-mark">{mark}</span>
          <h3>{title}</h3>
        </div>

        <ChoiceGrid
          span={COLUMNS}
          caption={aiAccessDialogAppData()}
          rows={CATEGORIES}
          choices={APP_CATEGORY_CHOICES}
          value={(id) => (categoryLocked(state, id) ? "not_shared" : appCategoryChoice(own, id))}
          locked={(id) => categoryLocked(state, id)}
          onPick={(id, choice) => onChange({ categories: { [id]: choice } })}
          disabled={saving}
        />
        {locks && (
          <p className="intel-access-legend">
            <Icon name="lock" size={13} />
            {aiAccessDialogHeldForAll()}
          </p>
        )}
        <ChoiceGrid
          span={COLUMNS}
          caption={aiAccessDialogAppChanges()}
          rows={GROUPS}
          choices={GROUP_CHOICES}
          value={(id) => (groupLocked(state, id) ? "off" : appGroupChoice(own, id))}
          locked={(id) => groupLocked(state, id)}
          onPick={(id, choice) => onChange({ groups: { [id]: choice } })}
          disabled={saving}
        />

        {revocable && <p className="intel-dialog-note">{aiAccessDialogRevokeNote()}</p>}

        {error && (
          <p className="ledger-form-error" role="alert">
            {error}
          </p>
        )}

        <div className="ledger-form-actions intel-access-actions">
          {revocable && (
            <Button variant="link" disabled={saving} onClick={onRevoke}>
              {aiAccessDialogRevoke()}
            </Button>
          )}
          {(held.categories.length > 0 || held.groups.length > 0) && (
            <Button variant="link" disabled={saving} onClick={() => onChange(MATCH)}>
              {aiAccessDialogMatchAllApps()}
            </Button>
          )}
          <Button variant="primary" onClick={onClose}>
            {aiAssistantsCardDone()}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

/** One grid: a column per choice, headed once, and a row per category or
 *  group. A row's radios share a name, so arrow keys move along the row, and
 *  each is labelled with its row and column ("Offer: Not shared"), since a
 *  table row cannot also be a radio group. */
function ChoiceGrid<R extends string, C extends string>({
  span,
  caption,
  rows,
  choices,
  value,
  locked,
  onPick,
  disabled,
}: {
  span: number;
  caption: string;
  rows: readonly Row<R>[];
  choices: readonly { id: C; name: () => string; tip?: () => string }[];
  value: (id: R) => C;
  /** A locked row cannot change: its taken choice stays, disabled, and every
   *  other choice is a lock. */
  locked?: (id: R) => boolean;
  onPick: (id: R, choice: C) => void;
  disabled: boolean;
}) {
  const notes = useId();
  return (
    <table className="intel-access-grid">
      <caption>{caption}</caption>
      <thead>
        <tr>
          <td />
          {choices.map((choice) => (
            <th key={choice.id} scope="col">
              {choice.name()}
              {choice.tip && <InfoTip>{choice.tip()}</InfoTip>}
            </th>
          ))}
          {pad(span - choices.length)}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const name = row.name();
          const fixed = locked?.(row.id) ?? false;
          const taken = value(row.id);
          const noteId = row.note ? `${notes}-${row.id}` : undefined;
          return (
            <Fragment key={row.id}>
              <tr>
                <th scope="row">{name}</th>
                {choices.map((choice) => (
                  <td key={choice.id}>
                    {fixed && taken !== choice.id ? (
                      <span className="intel-access-lock" role="img" aria-label={aiAccessDialogLockedCell({ row: name })}>
                        <Icon name="lock" size={15} />
                      </span>
                    ) : (
                      <input
                        type="radio"
                        className="intel-access-cell"
                        name={`access-${row.id}`}
                        checked={taken === choice.id}
                        disabled={disabled || fixed}
                        aria-label={aiAccessDialogCell({ row: name, column: choice.name() })}
                        aria-describedby={noteId}
                        onChange={() => onPick(row.id, choice.id)}
                      />
                    )}
                  </td>
                ))}
                {pad(span - choices.length)}
              </tr>
              {row.note && (
                <tr>
                  <td colSpan={span + 1} className="intel-access-note" id={noteId}>{row.note()}</td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

/** Empty choice columns that keep a shorter grid in step with the longer. */
const pad = (count: number) =>
  Array.from({ length: count }, (_, i) => <td key={`pad-${i}`} className="intel-access-pad" aria-hidden="true" />);
