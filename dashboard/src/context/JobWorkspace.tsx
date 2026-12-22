import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { shellApi, type CompareScope } from "../api/shell";
import { COMPARE_ROUTE, coverBackground, listScreenOf, positionKey, positionPath } from "../routing/paths";

/* Three roles, not four (docs/ui.md "Cover"). The screen is a grid plus one
 * full description diff per role past the first: at four there are six
 * job-description columns below the fold, none of them comparable to each
 * other, and the attribute grid runs out of horizontal room. Named once here
 * and READ from the context value (`compareCap`) rather than imported —
 * naming this constant from a lazy chunk promotes it to a live export of the
 * shell chunk. */
const COMPARE_CAP = 3;

const sameOrder = (a: readonly number[], b: readonly number[]) =>
  a.length === b.length && a.every((id, i) => id === b[i]);

/** What a gesture does to a selection, whichever selection it is made to. */
type CompareChange = (ids: number[]) => number[];

const SCOPES: readonly CompareScope[] = ["radar", "pipeline"];

/** One value per list screen. */
type PerScope<T> = Record<CompareScope, T>;
const perScope = <T,>(make: () => T): PerScope<T> => ({ radar: make(), pipeline: make() });

/**
 * What the reader is DOING with jobs: the compare selection, what they have
 * opened, and the verbs that change either.
 *
 * TWO contexts, because a context re-renders everyone who reads it whenever its
 * VALUE identity changes, and the verbs never change while the selection
 * changes constantly. `StatisticsRoute` wants only `openJob`; joined, it
 * would re-render on every compare toggle on any screen.
 */

export interface JobWorkspaceValue {
  /** The compare selection of the list screen the reader is on (`compareScope`):
   *  Radar and the Pipeline each keep their own, so what is picked on one is not
   *  picked on the other (docs/decisions/0002-compare-per-screen.md). A role or
   *  Compare opened over a screen works on that screen's. Server-backed, so a
   *  reload keeps the roles the way it keeps the star beside the same row. */
  compareIds: Set<number>;
  /** Which screen's selection `compareIds` is. */
  compareScope: CompareScope;
  compareFull: boolean;
  /** How many roles the comparison holds. A value, not an import: every
   *  surface that states the cap ("Compare is full (max 3)", "2 of 3") reads
   *  it from here. */
  compareCap: number;
  /** False until the stored selection has been read once. An empty selection
   *  and an unread one look identical and mean opposite things — Compare would
   *  otherwise flash "pick at least 2 roles" at someone arriving with four. */
  compareHydrated: boolean;
  /** The last write did not reach the store, so what is on screen is not what
   *  would come back on a reload. Stated here; this is F2 and cannot reach a
   *  toast itself, so the shell's `CompareSaveAlert` raises one at any
   *  selection size and the beacon's reveal repeats it. Clears on
   *  the next write that lands, which replace-all makes automatic. */
  compareSyncFailed: boolean;
  viewedIds: Set<number>;
  /** Bumped by every save the server confirmed, so lists of saved state
   *  re-read (the Board's, Saved's). Written only through `savedChanged`. */
  favVersion: number;
  /** The newest confirmed save: which posting, and whether it is now saved.
   *  For a screen that draws roles and patches one in place rather than
   *  re-reading (Compare). Null until a save lands. */
  lastSaved: SavedChange | null;
}

/** A save the server confirmed, as `useSaveCommand` announces it. */
export interface SavedChange {
  jobId: number;
  saved: boolean;
}

/** The verbs act on the selection of the screen the reader is on when they run. */
export interface JobActions {
  toggleCompare: (id: number) => void;
  setCompare: (ids: number[]) => void;
  clearCompare: () => void;
  /** Forget roles whose job is gone. The store cascades on job deletion, so
   *  this covers only the window where a job closed while the tab was open —
   *  the roster fetch is what discovers it, and a silent drop there would
   *  leave the count claiming a role it never drew. */
  dropCompare: (ids: number[]) => void;
  /** Send the selection on screen again after a write that did not land
   *  (`compareSyncFailed`). The shell's alert offers it. */
  retryCompare: () => void;
  /** Open the comparison as a cover over the current page (or over a role
   *  cover's background). No-op when already on it. */
  openCompare: () => void;
  /** Open an opportunity's full-screen detail route. Any tab's cards can call
   *  this; it navigates and preserves the current page as the return target so
   *  browser back/forward and direct links behave correctly. When the caller
   *  knows the company slug (list rows, notifications) it builds the canonical
   *  company-scoped position URL (/company/:slug/job/:id); otherwise it falls
   *  back to /job/:id, which self-canonicalizes once the job loads.
   *
   *  `over` names the page the posting belongs to when that is not the page
   *  the reader is on (a top pick opened from a notification belongs to Top
   *  picks). That page is entered first and the posting covers it, so the
   *  history reads as if the reader had gone there and opened the posting:
   *  Back closes the posting onto that page, and once more returns to where
   *  the reader was. */
  openJob: (id: number, companySlug?: string | null, options?: { over?: string }) => void;
  markJobViewed: (id: number) => void;
  /** Announce a confirmed save. Called by `useSaveCommand`, never by a screen:
   *  the command decides which writes count. */
  savedChanged: (change: SavedChange) => void;
}

const ValueCtx = createContext<JobWorkspaceValue | null>(null);
const ActionsCtx = createContext<JobActions | null>(null);

export function JobWorkspaceProvider({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  // Both through refs, and for the same reason: neither identity is stable.
  // `location` changes on every navigation, and react-router v7's `navigate` is
  // NOT stable either (App.tsx's first-run guard depends on the same fact).
  // A verb that closes over them directly would churn this context's value on
  // every navigation, which is the thing the split exists to prevent.
  const locationRef = useRef(location);
  locationRef.current = location;
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;

  // The screen whose selection is on show and whose selection the verbs
  // change. A string, so a navigation within one screen changes nothing here.
  const scope = listScreenOf(location);
  const scopeRef = useRef(scope);
  scopeRef.current = scope;

  const [selections, setSelections] = useState<PerScope<readonly number[]>>(() => perScope(() => []));
  const [hydrated, setHydrated] = useState<PerScope<boolean>>(() => perScope(() => false));
  const [syncFailed, setSyncFailed] = useState<PerScope<boolean>>(() => perScope(() => false));
  const [viewedIds, setViewedIds] = useState<Set<number>>(new Set());
  const viewedIdsRef = useRef<Set<number>>(new Set());
  // One state, so a save re-renders readers once: the version the lists key
  // on and the change a patching screen reads move together.
  const [saves, setSaves] = useState<{ version: number; last: SavedChange | null }>({ version: 0, last: null });

  // Each screen's selection as an ORDERED list, mirrored in a ref. Order is
  // contract — the beacon docks level with the role picked last — and the verbs
  // need to read the current set without depending on it, or the actions object
  // would change identity on every toggle and undo the value/verb split.
  const compareRef = useRef<PerScope<number[]>>(perScope(() => []));
  // Per screen, the set we want stored, and whether a write is already in
  // flight. Writes are serialized rather than fired per toggle: two PUTs
  // racing can land out of order, and the loser would be the newer one.
  const desiredRef = useRef<PerScope<number[] | null>>(perScope(() => null));
  const writingRef = useRef<PerScope<boolean>>(perScope(() => false));
  // Set by a screen's first local change. A hydrate that arrives after the
  // user has already picked something must not overwrite it with the older
  // stored set.
  const touchedRef = useRef<PerScope<boolean>>(perScope(() => false));

  // Screens whose stored selection could not be read, and what was done on a
  // screen before its stored selection was known. A write replaces the whole
  // set, so one from an unread screen reads it first and does the same to it.
  const unreadRef = useRef<PerScope<boolean>>(perScope(() => false));
  const knownRef = useRef<PerScope<boolean>>(perScope(() => false));
  const pendingRef = useRef<PerScope<CompareChange[]>>(perScope(() => []));

  const show = useCallback((at: CompareScope, ids: number[]) => {
    compareRef.current[at] = ids;
    setSelections((prev) => ({ ...prev, [at]: ids }));
  }, []);
  const markFailed = useCallback((at: CompareScope, failed: boolean) => {
    setSyncFailed((prev) => (prev[at] === failed ? prev : { ...prev, [at]: failed }));
  }, []);

  const flush = useCallback(async (at: CompareScope) => {
    if (writingRef.current[at]) return;
    writingRef.current[at] = true;
    try {
      while (desiredRef.current[at] !== null) {
        let send = desiredRef.current[at];
        desiredRef.current[at] = null;
        try {
          if (unreadRef.current[at] && !knownRef.current[at]) {
            const { job_ids: kept } = await shellApi.compareSelection(at);
            knownRef.current[at] = true;
            send = pendingRef.current[at].reduce((ids, change) => change(ids), kept);
            desiredRef.current[at] = null;
            show(at, send);
          }
          const stored = await shellApi.setCompareSelection(at, send);
          knownRef.current[at] = true;
          pendingRef.current[at] = [];
          markFailed(at, false);
          // The response is authoritative — it has dropped ids past the cap and
          // ids whose job is gone. Adopt it only when nothing newer is queued;
          // an echo for a superseded write would walk the selection backwards.
          if (desiredRef.current[at] === null && !sameOrder(compareRef.current[at], stored.job_ids)) {
            show(at, stored.job_ids);
          }
        } catch {
          // The selection stays on screen: it is the user's work, and discarding
          // it would make picks vanish, which this store exists to prevent. The
          // fact is recorded here and SHOWN by the beacon — a context is F2 and
          // may not reach the presentation tier to raise a toast of its own.
          // Replace-all is what makes recovery free: the next successful write
          // carries the whole set, so a restored connection self-heals with no
          // retry queue.
          markFailed(at, true);
        }
      }
    } finally {
      writingRef.current[at] = false;
    }
  }, [markFailed, show]);

  /** Move the selection of the screen the reader is on locally NOW and
   *  persist behind it. The gesture is hover-speed and must not wait on a
   *  round trip. */
  const applyCompare = useCallback(
    (change: CompareChange) => {
      const at = scopeRef.current;
      const next = change(compareRef.current[at]);
      if (!knownRef.current[at]) pendingRef.current[at].push(change);
      touchedRef.current[at] = true;
      show(at, next);
      desiredRef.current[at] = next;
      void flush(at);
    },
    [flush, show],
  );

  // Read every screen's stored selection once, on mount.
  useEffect(() => {
    let live = true;
    for (const at of SCOPES) {
      shellApi
        .compareSelection(at)
        .then((stored) => {
          if (!live || touchedRef.current[at]) return;
          knownRef.current[at] = true;
          // Clamped: a selection stored under an older, larger cap must not
          // come back over it. The store clamps too — this is the client
          // refusing to render more columns than the screen has.
          show(at, stored.job_ids.slice(0, COMPARE_CAP));
        })
        .catch(() => {
          // Nothing to show but the empty set, which is what is already on
          // screen. A background read that fails stays quiet; the first write
          // reads again, and will surface any real outage.
          unreadRef.current[at] = true;
        })
        .finally(() => {
          if (live) setHydrated((prev) => ({ ...prev, [at]: true }));
        });
    }
    return () => {
      live = false;
    };
  }, [show]);

  const toggleCompare = useCallback(
    (id: number) => {
      const current = compareRef.current[scopeRef.current];
      if (current.includes(id)) {
        applyCompare((ids) => ids.filter((existing) => existing !== id));
      } else if (current.length < COMPARE_CAP) {
        // Past the cap the newest pick stays, being the one just made.
        applyCompare((ids) => (ids.includes(id) ? ids : [...ids, id].slice(-COMPARE_CAP)));
      }
      // At the cap an unselected row changes nothing, so it writes nothing.
    },
    [applyCompare],
  );

  const setCompare = useCallback(
    (ids: number[]) => applyCompare(() => ids.slice(0, COMPARE_CAP)),
    [applyCompare],
  );

  const clearCompare = useCallback(() => applyCompare(() => []), [applyCompare]);

  const dropCompare = useCallback(
    (ids: number[]) => {
      if (ids.length === 0) return;
      const gone = new Set(ids);
      const current = compareRef.current[scopeRef.current];
      if (current.some((id) => gone.has(id))) applyCompare((ids) => ids.filter((id) => !gone.has(id)));
    },
    [applyCompare],
  );

  const retryCompare = useCallback(() => {
    const at = scopeRef.current;
    markFailed(at, false);
    desiredRef.current[at] = compareRef.current[at];
    void flush(at);
  }, [flush, markFailed]);

  const markJobViewed = useCallback((id: number) => {
    if (viewedIdsRef.current.has(id)) return;
    viewedIdsRef.current.add(id);
    setViewedIds(new Set(viewedIdsRef.current));
    void shellApi.markJobViewed(id).catch(() => {
      viewedIdsRef.current.delete(id);
      setViewedIds(new Set(viewedIdsRef.current));
    });
  }, []);

  const openJob = useCallback(
    (id: number, companySlug?: string | null, options?: { over?: string }) => {
      markJobViewed(id);
      const current = locationRef.current;
      const over = options?.over;
      if (over && (coverBackground(current) as { pathname: string }).pathname !== over) {
        // Two entries: the page, then the posting over it. The page's own
        // entry is what Back lands on, so the cover's background is that page
        // as a fresh visit would show it.
        const page = { pathname: over, search: "", hash: "", state: null, key: "default" };
        navigateRef.current(over);
        navigateRef.current(companySlug ? positionPath(companySlug, id) : `/job/${id}`, { state: { backgroundLocation: page } });
        return;
      }
      // When already viewing a job overlay, keep the original page underneath as
      // the background so back/forward walks job→job→list rather than nesting.
      // A comparison is the one cover a role stacks ON (one level,
      // docs/ui.md "Cover"): Back from a column's role
      // returns to the comparison, and from there to the list.
      const to = companySlug ? positionPath(companySlug, id) : `/job/${id}`;
      // A posting that is the page itself (reached by its link) has nothing
      // under it to keep: the next posting takes its place as the page, in
      // the same cover, and Back returns to it (`steppedFrom`).
      const isPage = (current.state as { backgroundLocation?: unknown } | null)?.backgroundLocation == null;
      if (isPage && positionKey(current.pathname)) {
        navigateRef.current(to, { state: { steppedFrom: "posting" } });
        return;
      }
      const background = current.pathname === COMPARE_ROUTE ? current : coverBackground(current);
      navigateRef.current(to, { state: { backgroundLocation: background } });
    },
    [markJobViewed],
  );

  /** Open the comparison as a cover over the page the reader is on. From a
   *  role cover it covers that cover's background — the list — so Back lands
   *  where the picking happened. */
  const openCompare = useCallback(() => {
    const current = locationRef.current;
    if (current.pathname === COMPARE_ROUTE) return;
    navigateRef.current(COMPARE_ROUTE, { state: { backgroundLocation: coverBackground(current) } });
  }, []);

  const savedChanged = useCallback(
    (change: SavedChange) => setSaves((prev) => ({ version: prev.version + 1, last: change })),
    [],
  );

  const shown = selections[scope];
  const compareIds = useMemo(() => new Set(shown), [shown]);
  const value = useMemo<JobWorkspaceValue>(
    () => ({
      compareIds,
      compareScope: scope,
      compareFull: compareIds.size >= COMPARE_CAP,
      compareCap: COMPARE_CAP,
      compareHydrated: hydrated[scope],
      compareSyncFailed: syncFailed[scope],
      viewedIds,
      favVersion: saves.version,
      lastSaved: saves.last,
    }),
    [compareIds, scope, hydrated, syncFailed, viewedIds, saves],
  );

  // Every dep is stable, so this object is created once and no consumer of the
  // verbs alone ever re-renders because of this provider.
  const actions = useMemo<JobActions>(
    () => ({
      toggleCompare,
      setCompare,
      clearCompare,
      dropCompare,
      retryCompare,
      openJob,
      openCompare,
      markJobViewed,
      savedChanged,
    }),
    [toggleCompare, setCompare, clearCompare, dropCompare, retryCompare, openJob, openCompare, markJobViewed, savedChanged],
  );

  return (
    <ActionsCtx.Provider value={actions}>
      <ValueCtx.Provider value={value}>{children}</ValueCtx.Provider>
    </ActionsCtx.Provider>
  );
}

export function useJobWorkspace(): JobWorkspaceValue {
  const v = useContext(ValueCtx);
  if (!v) throw new Error("useJobWorkspace must be used within JobWorkspaceProvider");
  return v;
}

export function useJobActions(): JobActions {
  const v = useContext(ActionsCtx);
  if (!v) throw new Error("useJobActions must be used within JobWorkspaceProvider");
  return v;
}

export { COMPARE_CAP };
