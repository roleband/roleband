// Where the checks look, on the Top picks card: the roles, levels, places and
// work modes Top picks reads, apart from the Radar's filters (decision 0037),
// and the dialog that changes them. A change is the one the assistant makes
// (`picks.scope.patch`), sent to the app's own route: values added and
// removed, counted with a dry run before Save, and answered with the change
// that undoes it, which the saved toast offers.
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import {
  api,
  type PicksScopeChange,
  type PicksScopeInput,
  type PicksScopeRead,
  type PicksScopeResult,
  type PicksScopeView,
} from "../../api";
import { errorText } from "../../api/errorText";
import { ApiError } from "../../api/transport";
import {
  aiAimLineCancel,
  aiAimLineSave,
  aiTopPicksCardScope,
  aiTopPicksCardScopeCount,
  aiTopPicksCardScopeDiffers,
  aiTopPicksCardScopeEdit,
  aiTopPicksCardScopeFollows,
  aiTopPicksCardScopeLevels,
  aiTopPicksCardScopeLoadFailed,
  aiTopPicksCardScopeModeUnknown,
  aiTopPicksCardScopeModes,
  aiTopPicksCardScopeModesAny,
  aiTopPicksCardScopeMore,
  aiTopPicksCardScopePlaces,
  aiTopPicksCardScopePlacesAny,
  aiTopPicksCardScopeRoles,
  aiTopPicksScopeCountFailed,
  aiTopPicksScopeCounting,
  aiTopPicksScopeCounts,
  aiTopPicksScopeEmpty,
  aiTopPicksScopeIntro,
  aiTopPicksScopeKindMore,
  aiTopPicksScopeOverLimit,
  aiTopPicksScopePlaceNone,
  aiTopPicksScopePlaceRemove,
  aiTopPicksScopePlaceSearch,
  aiTopPicksScopePlacesMore,
  aiTopPicksScopeSaveFailed,
  aiTopPicksScopeSaved,
  aiTopPicksScopeUndoFailed,
  aiTopPicksScopeUndone,
} from "../../copy/gen/ai";
import { commonUndo } from "../../copy/gen/common";
import { placeName, roleName, trackName } from "../../copy/vocab";
import { LEVEL_NOT_PLACED_OPTION } from "../../copy/vocabulary";
import { BAND_LABEL, BAND_ORDER, WORKPLACE_LABEL } from "../../labels";
import { Button, Dialog, Icon, PickLayer, PickList, pickListField, pickMatches, ResourceLoadState, SearchField, useToast } from "../../ui";
import {
  changeOf,
  draftOf,
  emptied,
  holdsEveryPlace,
  isEmptyChange,
  toggled,
  UNSTATED,
  withFamily,
  withKind,
  WORK_MODES,
  type Filter,
  type ScopeDraft,
} from "./topPicksScopeModel";

/** How long the draft rests before its counts are asked for. */
const COUNT_DELAY_MS = 300;

type Place = PicksScopeRead["places"][number];

const levelName = (level: string) => (level === UNSTATED ? LEVEL_NOT_PLACED_OPTION() : BAND_LABEL[level] ?? level);
const modeName = (mode: string) => (mode === "unknown" ? aiTopPicksCardScopeModeUnknown() : WORKPLACE_LABEL[mode] ?? mode);
/** The change that puts a save back, as the engine answers it: no dry run. */
type Undo = Omit<PicksScopeInput, "dry_run">;

const isMoved = (e: unknown) => e instanceof ApiError && e.code === "picks-scope-moved";

export function TopPicksScopeRow() {
  const read = useAsyncResource((signal) => api.picksScope(signal), []);
  const { mutate, refresh } = read;
  const { toast } = useToast();
  const [editing, setEditing] = useState(false);
  const headingId = useId();

  const reread = useCallback(() => refresh({ preserveData: true }), [refresh]);

  const show = useCallback((scope: PicksScopeView) => {
    mutate((current) => (current ? { ...current, scope } : current));
  }, [mutate]);

  const undo = useCallback(async (change: Undo) => {
    try {
      const back = await api.changePicksScope({ ...change, dry_run: false });
      show(back.scope);
      toast({ key: "top-picks-scope", text: aiTopPicksScopeUndone() });
    } catch (e) {
      toast({ key: "top-picks-scope", tone: "error", text: errorText(e, aiTopPicksScopeUndoFailed()) });
      if (isMoved(e)) void refresh({ preserveData: true });
    }
  }, [refresh, show, toast]);

  const saved = useCallback((result: PicksScopeResult) => {
    setEditing(false);
    show(result.scope);
    const back = result.undo?.arguments as Undo | undefined;
    toast({
      key: "top-picks-scope",
      text: aiTopPicksScopeSaved(),
      action: back ? { label: commonUndo(), onClick: () => void undo(back) } : undefined,
    });
  }, [show, toast, undo]);

  if (read.loading) return <ResourceLoadState error={null} />;
  if (read.error || !read.data) {
    return <ResourceLoadState error={read.error} failed={aiTopPicksCardScopeLoadFailed()} onRetry={read.retry} />;
  }
  const { scope } = read.data;
  return (
    <div className="intel-picks-row intel-scope-row" role="group" aria-labelledby={headingId}>
      <div className="intel-picks-row-copy">
        <h3 className="intel-picks-row-name" id={headingId}>{aiTopPicksCardScope()}</h3>
        <ScopeSummary read={read.data} />
        <span className="intel-picks-row-note">
          {scope.source === "board"
            ? aiTopPicksCardScopeFollows()
            : scope.board_differs.length > 0 ? aiTopPicksCardScopeDiffers() : null}
          {" "}
          {aiTopPicksCardScopeCount({ count: scope.counts.open_roles })}
        </span>
      </div>
      <Button onClick={() => setEditing(true)}>{aiTopPicksCardScopeEdit()}</Button>
      {editing && (
        <ScopeDialog
          read={read.data}
          onCancel={() => setEditing(false)}
          onSaved={saved}
          onMoved={reread}
        />
      )}
    </div>
  );
}

/** Past this many values a filter's summary names the rest by their count. */
const SUMMARY_MOST = 12;
/** Past this many places the dialog shows the rest on request. */
const CHIPS_MOST = 24;

/** The four filters, each a name over the values it holds. */
function ScopeSummary({ read }: { read: PicksScopeRead }) {
  const { filters } = read.scope;
  const byPlace = useMemo(() => new Map(read.places.map((place) => [place.slug, place])), [read.places]);
  const roles = [...new Set(filters.roles.flatMap((role) =>
    role.families === null ? [trackName(role.track)] : role.families.map((family) => roleName(family))))];
  const places = holdsEveryPlace(filters.places, read.places, read.scope.copied_along.excepted_places) ? [aiTopPicksCardScopePlacesAny()] : filters.places.map((slug) => {
    const place = byPlace.get(slug);
    return place ? placeName(place) : slug;
  });
  const rows: [string, string[]][] = [
    [aiTopPicksCardScopeRoles(), roles],
    [aiTopPicksCardScopeLevels(), filters.levels.map(levelName)],
    [aiTopPicksCardScopePlaces(), places],
    [aiTopPicksCardScopeModes(), filters.work_modes === null ? [aiTopPicksCardScopeModesAny()] : filters.work_modes.map(modeName)],
  ];
  return (
    <dl className="intel-scope-summary">
      {rows.map(([name, values]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>
            <ul className="intel-scope-values">
              {values.slice(0, SUMMARY_MOST).map((value, i) => <li key={`${i}:${value}`}>{value}</li>)}
              {values.length > SUMMARY_MOST && <li>{aiTopPicksCardScopeMore({ count: values.length - SUMMARY_MOST })}</li>}
            </ul>
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** The counts of one change: of is the change they were asked for, so a
 *  draft that moved on is not taken as counted. */
type Counted =
  | { state: "idle" }
  | { state: "counting"; of: PicksScopeChange }
  | { state: "counted"; of: PicksScopeChange; result: PicksScopeResult }
  | { state: "failed"; of: PicksScopeChange };

function ScopeDialog({ read, onCancel, onSaved, onMoved }: {
  read: PicksScopeRead;
  onCancel: () => void;
  onSaved: (result: PicksScopeResult) => void;
  onMoved: () => Promise<void>;
}) {
  const base = read.scope;
  const [draft, setDraft] = useState<ScopeDraft>(() => draftOf(base.filters));
  // The scope read again after it moved replaces the draft, during render so
  // it never lands after a click.
  const [revision, setRevision] = useState(base.revision);
  if (revision !== base.revision) {
    setRevision(base.revision);
    setDraft(draftOf(base.filters));
  }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ cause: unknown; fallback?: () => string } | null>(null);
  // An edit answers what the last failure said, so the failure goes with it.
  const edit = useCallback((next: ScopeDraft | ((was: ScopeDraft) => ScopeDraft)) => {
    setError(null);
    setDraft(next);
  }, []);
  const [counted, setCounted] = useState<Counted>({ state: "idle" });
  const change = useMemo(() => changeOf(base.filters, draft), [base.filters, draft]);
  const empty = emptied(draft);
  const ready = !isEmptyChange(change) && empty.length === 0;

  const moved = useCallback(async (e: unknown) => {
    setError({ cause: e });
    await onMoved();
  }, [onMoved]);

  // The counts of the change as it stands, asked once the draft rests; an
  // answer a later draft superseded is dropped.
  const asked = useRef(0);
  useEffect(() => {
    const ask = ++asked.current;
    if (!ready) {
      setCounted({ state: "idle" });
      return;
    }
    setCounted({ state: "counting", of: change });
    const timer = window.setTimeout(() => {
      api.changePicksScope({ ...change, if_revision: base.revision, dry_run: true }).then(
        (result) => { if (ask === asked.current) setCounted({ state: "counted", of: change, result }); },
        (e: unknown) => {
          if (ask !== asked.current) return;
          setCounted({ state: "failed", of: change });
          if (isMoved(e)) void moved(e);
        },
      );
    }, COUNT_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [base.revision, change, moved, ready]);

  // Save waits for this draft's own count; one that failed still saves, as
  // the failure says.
  const saveable = ready && (counted.state === "counted" || counted.state === "failed") && counted.of === change;

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.changePicksScope({ ...change, if_revision: base.revision, dry_run: false }));
    } catch (e) {
      setBusy(false);
      if (isMoved(e)) await moved(e);
      else setError({ cause: e, fallback: aiTopPicksScopeSaveFailed });
    }
  };

  return (
    <Dialog
      isOpen
      onClose={busy ? () => undefined : onCancel}
      label={aiTopPicksCardScope()}
      width={640}
      closeOnScrim={false}
      className="app-overlay"
    >
      <div className="ledger-form intel-scope-form">
        <h3>{aiTopPicksCardScope()}</h3>
        <p className="intel-picks-row-note">{aiTopPicksScopeIntro()}</p>
        {/* Held while a save is out: an edit made then would close unsaved. */}
        <fieldset className="intel-scope-fields" disabled={busy}>
          <RolesField read={read} draft={draft} onChange={edit} empty={empty} />
          <ChoicesField
            name={aiTopPicksCardScopeLevels()}
            filter="levels"
            values={[...BAND_ORDER, UNSTATED]}
            label={levelName}
            chosen={draft.levels}
            onChange={(value, on) => edit((d) => toggled(d, "levels", value, on))}
            empty={empty}
          />
          <PlacesField read={read} draft={draft} onChange={edit} empty={empty} />
          <ChoicesField
            name={aiTopPicksCardScopeModes()}
            filter="work_modes"
            values={[...WORK_MODES]}
            label={modeName}
            chosen={draft.modes}
            onChange={(value, on) => edit((d) => toggled(d, "modes", value, on))}
            empty={empty}
          />
        </fieldset>
        <Counts counted={counted} />
        {error && (
          <p className="ledger-form-error" role="alert">{errorText(error.cause, error.fallback?.())}</p>
        )}
        <div className="ledger-form-actions">
          <Button onClick={onCancel} disabled={busy}>{aiAimLineCancel()}</Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy || !saveable}>
            {aiAimLineSave()}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function EmptyNote({ filter, empty }: { filter: Filter; empty: Filter[] }) {
  if (!empty.includes(filter)) return null;
  return <p className="intel-picks-field-note" role="alert">{aiTopPicksScopeEmpty({ filter })}</p>;
}

/** Each kind of role as a box that holds all of it, its own kinds under it. */
function RolesField({ read, draft, onChange, empty }: {
  read: PicksScopeRead;
  draft: ScopeDraft;
  onChange: (next: ScopeDraft) => void;
  empty: Filter[];
}) {
  return (
    <fieldset className="intel-scope-group">
      <legend className="ledger-form-group-label">{aiTopPicksCardScopeRoles()}</legend>
      {read.kinds.map((kind) => (
        <KindChoice key={kind.track} track={kind.track} filed={kind.families} draft={draft} onChange={onChange} />
      ))}
      <EmptyNote filter="roles" empty={empty} />
    </fieldset>
  );
}

function KindChoice({ track, filed, draft, onChange }: {
  track: string;
  filed: string[];
  draft: ScopeDraft;
  onChange: (next: ScopeDraft) => void;
}) {
  const held = draft.roles.get(track);
  const some = held !== undefined && held !== null;
  const [open, setOpen] = useState(some);
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (box.current) box.current.indeterminate = some;
  }, [some]);
  const familiesId = useId();
  return (
    <div className="intel-scope-kind">
      <div className="intel-scope-kind-head">
        <label className="intel-scope-choice">
          <input
            ref={box}
            type="checkbox"
            checked={held === null}
            onChange={() => onChange(withKind(draft, track, held !== null))}
          />
          {trackName(track)}
        </label>
        {filed.length > 0 && (
          <Button
            variant="icon"
            size="sm"
            aria-expanded={open}
            aria-controls={familiesId}
            aria-label={aiTopPicksScopeKindMore({ kind: trackName(track) })}
            onClick={() => setOpen((was) => !was)}
          >
            <Icon name={open ? "chevronUp" : "chevronDown"} size={14} />
          </Button>
        )}
      </div>
      {open && (
        <div className="intel-scope-families" id={familiesId}>
          {filed.map((family) => (
            <label key={family} className="intel-scope-choice">
              <input
                type="checkbox"
                checked={held === null || (held?.has(family) ?? false)}
                onChange={(event) => onChange(withFamily(draft, track, filed, family, event.target.checked))}
              />
              {roleName(family)}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

function ChoicesField({ name, filter, values, label, chosen, onChange, empty }: {
  name: string;
  filter: Filter;
  values: string[];
  label: (value: string) => string;
  chosen: ReadonlySet<string>;
  onChange: (value: string, on: boolean) => void;
  empty: Filter[];
}) {
  return (
    <fieldset className="intel-scope-group">
      <legend className="ledger-form-group-label">{name}</legend>
      <div className="intel-scope-choices">
        {values.map((value) => (
          <label key={value} className="intel-scope-choice">
            <input
              type="checkbox"
              checked={chosen.has(value)}
              onChange={(event) => onChange(value, event.target.checked)}
            />
            {label(value)}
          </label>
        ))}
      </div>
      <EmptyNote filter={filter} empty={empty} />
    </fieldset>
  );
}

/** The places chosen, each with its own Remove, and a search that adds one
 *  the scope can name. Its matches open in a layer under the field, so the
 *  window keeps its size and place while the person types; every match can
 *  be reached. */
function PlacesField({ read, draft, onChange, empty }: {
  read: PicksScopeRead;
  draft: ScopeDraft;
  onChange: (next: ScopeDraft) => void;
  empty: Filter[];
}) {
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  // Escape or a press outside put the layer away; typing brings it back.
  const [shut, setShut] = useState(false);
  const [field, setField] = useState<HTMLElement | null>(null);
  const fieldRef = useCallback((input: HTMLInputElement | null) => setField(input?.parentElement ?? null), []);
  const listId = useId();
  const named = useMemo(
    () => read.places.map((place: Place) => ({ slug: place.slug, name: placeName(place) })),
    [read.places],
  );
  const chosen = named.filter((place) => draft.places.has(place.slug));
  // Every place is one chip, whose removal clears them all; a long list of
  // chosen ones shows its first and the rest on request.
  const every = holdsEveryPlace(draft.places, read.places, read.scope.copied_along.excepted_places);
  const [whole, setWhole] = useState(false);
  const shown = every ? [] : whole ? chosen : chosen.slice(0, CHIPS_MOST);
  const searching = query.trim() !== "";
  // Names that begin with what was typed first, then names that hold it,
  // each in catalog order.
  const found = pickMatches(named.filter((place) => !draft.places.has(place.slug)), query, (place) => place.name);
  const list = {
    id: listId,
    items: found,
    keyOf: (place: { slug: string }) => place.slug,
    active: Math.max(0, found.findIndex((place) => place.slug === cursor)),
    onActive: (index: number) => setCursor(found[index]?.slug ?? null),
    onPick: (place: { slug: string }) => {
      onChange(toggled(draft, "places", place.slug, true));
      setQuery("");
      setCursor(null);
    },
    open: searching && !shut,
    onOpen: () => setShut(false),
  };
  return (
    <fieldset className="intel-scope-group">
      <legend className="ledger-form-group-label">{aiTopPicksCardScopePlaces()}</legend>
      <ul className="intel-scope-places">
        {every && (
          <li className="intel-scope-place">
            {aiTopPicksCardScopePlacesAny()}
            <Button
              variant="icon"
              size="sm"
              aria-label={aiTopPicksScopePlaceRemove({ place: aiTopPicksCardScopePlacesAny() })}
              onClick={() => onChange({ ...draft, places: new Set() })}
            >
              <Icon name="close" size={12} />
            </Button>
          </li>
        )}
        {shown.map((place) => (
          <li key={place.slug} className="intel-scope-place">
            {place.name}
            <Button
              variant="icon"
              size="sm"
              aria-label={aiTopPicksScopePlaceRemove({ place: place.name })}
              onClick={() => onChange(toggled(draft, "places", place.slug, false))}
            >
              <Icon name="close" size={12} />
            </Button>
          </li>
        ))}
        {!every && shown.length < chosen.length && (
          <li>
            <Button variant="link" onClick={() => setWhole(true)}>
              {aiTopPicksScopePlacesMore({ count: chosen.length - shown.length })}
            </Button>
          </li>
        )}
      </ul>
      <SearchField
        ref={fieldRef}
        label={aiTopPicksScopePlaceSearch()}
        placeholder={aiTopPicksScopePlaceSearch()}
        value={query}
        onChange={(next) => {
          setQuery(next);
          setCursor(null);
          setShut(false);
        }}
        autoComplete="off"
        {...pickListField(list)}
      />
      <PickLayer open={searching && !shut} onClose={() => setShut(true)} field={field} label={aiTopPicksCardScopePlaces()}>
        {found.length === 0 ? (
          <p className="ui-picklist-none" role="status">{aiTopPicksScopePlaceNone()}</p>
        ) : (
          <PickList {...list} label={aiTopPicksCardScopePlaces()}>
            {(place) => <span className="intel-scope-found-name">{place.name}</span>}
          </PickList>
        )}
      </PickLayer>
      <EmptyNote filter="places" empty={empty} />
    </fieldset>
  );
}

/** What the change lets through, against now, once counted. */
function Counts({ counted }: { counted: Counted }) {
  let line: string | null = null;
  let over: string | null = null;
  if (counted.state === "counting") line = aiTopPicksScopeCounting();
  else if (counted.state === "failed") line = aiTopPicksScopeCountFailed();
  else if (counted.state === "counted") {
    const { result } = counted;
    const more = result.more_open_roles;
    line = aiTopPicksScopeCounts({
      count: result.scope.counts.open_roles,
      change: Math.abs(more),
      direction: more > 0 ? "more" : more < 0 ? "fewer" : "same",
    });
    if (result.scope.counts.over_daily_cap) {
      over = aiTopPicksScopeOverLimit({
        perDay: result.scope.counts.expected_per_day,
        cap: result.scope.counts.daily_cap,
      });
    }
  }
  return (
    <div className="intel-scope-counts" aria-live="polite">
      {line && <p className="intel-picks-row-note">{line}</p>}
      {over && <p className="intel-picks-row-note">{over}</p>}
    </div>
  );
}
