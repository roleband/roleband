import { useCallback, useEffect, useRef, useState } from "react";
import type { DependencyList } from "react";
import { keepAnswer, keptAnswer, writesSettled } from "../api/keptAnswers";

export interface AsyncResource<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  /** A preserve-data refresh is in flight. `data` is still the last good value,
   *  so a screen shows rows and a quiet activity hint, never a spinner. */
  refreshing: boolean;
  /** Why the last preserve-data refresh failed, while `data` stays good.
   *  Separate from `error` on purpose: a failed background poll must not blank
   *  a screen that is still showing valid rows, but it must not vanish either:
   *  polls may be quiet, never silent. */
  refreshError: Error | null;
  /** `data` answers the inputs before the current ones, drawn while the
   *  current request reads. Only ever true for a read made with `bridge`. */
  stale: boolean;
  mutate: (update: (current: T | null) => T | null) => void;
  /** Reload from scratch: clears data and shows the loading state. */
  retry: () => void;
  /** Re-run the current request. `preserveData` keeps the rows mounted and
   *  routes any failure to `refreshError` instead of `error`. Resolves when
   *  this attempt settles — awaiting it is how a caller sequences a mutation
   *  against the reload that follows it. */
  refresh: (options?: { preserveData?: boolean }) => Promise<void>;
}

/**
 * The one read-state vocabulary.
 *
 * Two orderings are enforced, and they are not the same:
 *
 *  - INPUTS CHANGE. The request key is derived during render, so the frame that
 *    changes the inputs already reports `loading` with no data: a screen never
 *    paints last query's rows under this query's heading.
 *  - REQUESTS RACE. Every start — mount, dep change, retry, refresh — takes the
 *    next generation, and only the newest generation may write. This is what a
 *    per-effect `active` flag cannot do: a poll and a row action are two starts
 *    against the SAME inputs, so nothing about the deps distinguishes them and
 *    without it the slower one wins by finishing last.
 *
 * The request receives an AbortSignal. Honouring it is optional — the guards
 * above already make a superseded response inert — but a transport that does
 * stops paying for work whose answer is already discarded.
 *
 * `keep` names a read whose last answer outlives the screen (api/keptAnswers):
 * opened again with the same inputs, it paints that answer at once and refreshes
 * it as a preserve-data refresh. Its dependencies are plain data, since they are
 * part of the name; a function among them keeps nothing. `retry` never paints a
 * kept answer: it is the reload from scratch.
 *
 * `hold` guards what the screen painted ahead of a write still in flight: a
 * preserve-data answer is dropped and the painted data stays, since the read
 * may have been answered from before the write landed. A write anywhere across
 * the read counts, so `hold` is asked as the read begins as well as when it
 * answers, and a paint in between drops the answer too. The case the answer
 * alone misses is a write in flight as the read begins: it can land before the
 * answer comes, leaving nothing to say a write was ever there. Each of them
 * owes the read again, and asking marks it owed: the write announces when it
 * lands, and the read that follows carries it. An update that leaves the same
 * data paints nothing and counts for none of this. A screen with nothing on it
 * takes the answer whatever `hold` or a paint says: there is nothing to
 * protect, and the answer is all that could fill it.
 *
 * `bridge` keeps the last answer drawn while a changed request reads, where
 * the inputs-change rule above would clear it: a list whose filter was switched
 * keeps its rows until the new ones arrive, instead of blinking through a
 * loading state. `stale` says the data answers the inputs before, so the screen
 * can mark it and must not act on it. A failure still clears it: the error
 * belongs to the current inputs, the rows to the old ones. `retry` never
 * bridges, since it is the reload from scratch.
 */
export function useAsyncResource<T>(
  request: (signal: AbortSignal) => Promise<T>,
  dependencies: DependencyList,
  options?: { keep?: string; hold?: () => boolean; bridge?: boolean },
): AsyncResource<T> {
  const requestRef = useRef(request);
  requestRef.current = request;
  const holdRef = useRef(options?.hold);
  holdRef.current = options?.hold;
  const [attempt, setAttempt] = useState(0);
  const keyRef = useRef<{
    dependencies: DependencyList;
    attempt: number;
    key: symbol;
    kept: string | null;
    seed: { value: unknown } | undefined;
    bridge: boolean;
  } | null>(null);
  const changed =
    keyRef.current === null ||
    keyRef.current.attempt !== attempt ||
    keyRef.current.dependencies.length !== dependencies.length ||
    dependencies.some((value, index) => !Object.is(value, keyRef.current!.dependencies[index]));
  // The null check is repeated here (it is also the first clause of
  // `changed`) because TS narrows a mutable ref property only through a
  // direct test, never through an alias.
  if (keyRef.current === null || changed) {
    const kept = options?.keep === undefined ? null : keptName(options.keep, dependencies);
    const retried = keyRef.current !== null && keyRef.current.attempt !== attempt;
    keyRef.current = {
      dependencies: [...dependencies],
      attempt,
      key: Symbol("async-resource"),
      kept,
      seed: kept === null || retried ? undefined : keptAnswer(kept),
      bridge: (options?.bridge ?? false) && !retried,
    };
  }
  const { key: requestKey, kept, seed, bridge } = keyRef.current;

  type State = {
    requestKey: symbol;
    data: T | null;
    error: Error | null;
    loading: boolean;
    refreshing: boolean;
    refreshError: Error | null;
    stale: boolean;
  };
  const [state, setState] = useState<State>(() => seeded<T>(requestKey, seed));

  // What the screen shows. Kept beside the state because an answer reads it
  // from a settled promise, which runs before the render that a write queued
  // just now would cause, so the state itself may still be a step behind. The
  // rule it serves: an answer is dropped only to protect painted data.
  const shown = useRef<T | null>(state.data);
  // Whether what is shown answers inputs before the current ones (a bridged
  // read). Such data answers nothing asked now, so no answer is dropped to
  // protect it.
  const shownStale = useRef(false);

  // The generation every write is checked against. A ref, not state: it must be
  // readable and writable synchronously from inside a settled promise.
  const generation = useRef(0);
  // Paints counted, so an answer can say whether the screen was painted while
  // it was out. A ref for the same reason as the generation.
  const paints = useRef(0);
  const mounted = useRef(true);
  const inFlight = useRef<AbortController | null>(null);
  // The key a refresh belongs to. A refresh that resolves after the inputs
  // changed answers a question nobody is asking any more.
  const keyForWrites = useRef(requestKey);
  keyForWrites.current = requestKey;
  const keptForWrites = useRef(kept);
  keptForWrites.current = kept;

  const toError = (error: unknown) =>
    error instanceof Error ? error : new Error("Request failed");

  /** Start one attempt. `preserveData` decides both what the screen shows while
   *  it runs and where a failure lands; a kept answer to `seed` it with is
   *  preserved data. */
  const start = useCallback((
    key: symbol,
    preserveData: boolean,
    keptAs: string | null,
    seed?: { value: unknown },
    bridging = false,
  ): Promise<void> => {
    const mine = ++generation.current;
    // A seeded read shows data too, so every rule about what may undo it is
    // this one's as well.
    const preserve = preserveData || seed !== undefined;
    const paintedAt = paints.current;
    // Asked as the read begins, not only when it answers: a write in flight
    // now may land before the answer comes, and then nothing holds reads any
    // more. Asking marks the read owed, so the run's end sets off another.
    const heldAtStart = preserve && (holdRef.current?.() ?? false);
    const since = writesSettled();
    inFlight.current?.abort();
    const controller = new AbortController();
    inFlight.current = controller;

    // A superseded or unmounted attempt writes nothing. Checked at settle time,
    // so it covers a request that was already in flight when the newer one began.
    const isCurrent = () => mounted.current && generation.current === mine && keyForWrites.current === key;

    // Bridged: the last answer stays drawn, marked stale, until this one comes.
    const bridged = !seed && !preserve && bridging ? shown.current : null;
    if (seed) shown.current = seed.value as T;
    else if (!preserve && bridged === null) shown.current = null;
    if (!preserve) shownStale.current = bridged !== null;
    setState((prev) =>
      seed
        ? seeded<T>(key, seed)
        : preserve
          ? { ...prev, requestKey: key, refreshing: true, refreshError: null }
          : bridged !== null
            ? { requestKey: key, data: bridged, error: null, loading: false, refreshing: false, refreshError: null, stale: true }
            : { requestKey: key, data: null, error: null, loading: true, refreshing: false, refreshError: null, stale: false },
    );

    let settled: Promise<T>;
    try {
      settled = requestRef.current(controller.signal);
    } catch (error: unknown) {
      // A request function that throws synchronously is still a failed request.
      settled = Promise.reject(error);
    }

    return settled.then(
      (data) => {
        if (!isCurrent()) return;
        // A write at either end of the read, or a paint while it was out. With
        // nothing painted there is nothing to protect, so the answer is taken,
        // as a load's is. The read is over either way: a screen that was still
        // loading when the refresh began stops loading here.
        const protecting = preserve && shown.current !== null && !shownStale.current;
        if (protecting && (heldAtStart || holdRef.current?.() || paints.current !== paintedAt)) {
          setState((prev) => ({ ...prev, loading: false, refreshing: false }));
          return;
        }
        shown.current = data;
        shownStale.current = false;
        if (keptAs !== null) keepAnswer(keptAs, data, since);
        setState({ requestKey: key, data, error: null, loading: false, refreshing: false, refreshError: null, stale: false });
      },
      (error: unknown) => {
        if (!isCurrent()) return;
        if (controller.signal.aborted) return;
        // Stale data is no last good result to keep showing: the failure is
        // the current inputs' own, as a bridged read's is.
        const keepShowing = preserve && !shownStale.current;
        if (!keepShowing) {
          shown.current = null;
          shownStale.current = false;
        }
        setState((prev) =>
          keepShowing
            ? { ...prev, refreshing: false, refreshError: toError(error) }
            : { requestKey: key, data: null, error: toError(error), loading: false, refreshing: false, refreshError: null, stale: false },
        );
      },
    );
  }, []);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      // Nothing may write after unmount, and the transport stops paying for an
      // answer with no reader.
      inFlight.current?.abort();
    };
  }, []);

  useEffect(() => {
    void start(requestKey, false, kept, seed, bridge);
  }, [requestKey, kept, seed, bridge, start]);

  const mutate = useCallback((update: (current: T | null) => T | null) => {
    const next = update(shown.current);
    // An update that leaves the same data paints nothing. Counting it would
    // make a read's answer stale on a screen with nothing to protect, and that
    // answer is the one thing that could have filled it.
    if (next === shown.current) return;
    shown.current = next;
    paints.current += 1;
    setState((current) => ({ ...current, data: next }));
  }, []);
  const retry = useCallback(() => setAttempt((value) => value + 1), []);
  const refresh = useCallback(
    (options?: { preserveData?: boolean }) =>
      start(keyForWrites.current, options?.preserveData ?? false, keptForWrites.current),
    [start],
  );

  if (state.requestKey !== requestKey) {
    // The inputs changed in THIS render; the effect has not run yet. Report the
    // load that is about to start rather than the previous query's answer: this
    // query's kept answer if it has one, else nothing, or the last answer
    // still drawn when the read bridges.
    if (!seed && bridge && shown.current !== null) {
      return {
        data: shown.current, error: null, loading: false, refreshing: false, refreshError: null, stale: true,
        mutate, retry, refresh,
      };
    }
    const next = seeded<T>(requestKey, seed);
    return {
      data: next.data, error: null, loading: next.loading, refreshing: next.refreshing, refreshError: null,
      stale: false, mutate, retry, refresh,
    };
  }
  return {
    data: state.data,
    error: state.error,
    loading: state.loading,
    refreshing: state.refreshing,
    refreshError: state.refreshError,
    stale: state.stale,
    mutate,
    retry,
    refresh,
  };
}

/** The name a kept answer is filed under, or null when a dependency is not
 *  plain data and so cannot be part of a name. */
function keptName(keep: string, dependencies: DependencyList): string | null {
  const plain = dependencies.every((value) =>
    typeof value !== "function" && typeof value !== "symbol" && typeof value !== "bigint");
  return plain ? `${keep}:${JSON.stringify(dependencies)}` : null;
}

/** The state a request starts in: its kept answer, refreshing, or a load. */
function seeded<T>(requestKey: symbol, seed: { value: unknown } | undefined) {
  return seed
    ? { requestKey, data: seed.value as T, error: null, loading: false, refreshing: true, refreshError: null, stale: false }
    : { requestKey, data: null, error: null, loading: true, refreshing: false, refreshError: null, stale: false };
}

/** Re-read a resource in place when `value` changes after mount, never for the
 *  value it mounted with.
 *
 *  For an epoch a screen re-reads on (`useSyncEpoch().referenceVersion`): the
 *  resource already fetched on mount, so reacting to the mount's value too is a
 *  second request for the same thing. Remembering the last value seen is what
 *  makes it a change; `value > 0` is not, since every mount after the first
 *  change sees a positive value. `refresh` is read at the change, so a new
 *  identity neither fires it nor goes stale. Lives here, not in a module of its
 *  own: every caller already loads this one, and a new shared chunk is a name
 *  the shell's preload table carries. */
export function useRefetchOn(value: unknown, refresh: AsyncResource<unknown>["refresh"]): void {
  const seen = useRef(value);
  const latest = useRef(refresh);
  useEffect(() => {
    latest.current = refresh;
  });
  useEffect(() => {
    if (Object.is(seen.current, value)) return;
    seen.current = value;
    void latest.current({ preserveData: true });
  }, [value]);
}
