import { useCallback } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { VIEW_FILTERS, readFilter, writeFilter, type BoardFilter, type PipelineView, type ViewFilter } from "./filters";

/** A filter kept in the address of the view on screen. The query belongs to
 *  the path it is on, so a view reads only its own filter and two views never
 *  share one. Typing is not a destination, so a change replaces the entry,
 *  and keeps the entry's history state.
 *  It holds only the kinds the view offers: one it does not, in an address
 *  typed or kept from elsewhere, is ignored and dropped on the next change.
 *  `offered` is read as a constant: a new array each render re-makes the setter. */
export function useFilterParams<K extends string>(
  offered: readonly K[],
): [ViewFilter<K>, (next: Partial<ViewFilter<K>>) => void] {
  const [params, setParams] = useSearchParams();
  const { state } = useLocation();
  const set = useCallback(
    (next: Partial<ViewFilter<K>>) =>
      setParams(
        (current) => writeFilter(current, { ...readFilter(current, offered), ...next }, offered),
        { replace: true, state },
      ),
    [setParams, state, offered],
  );
  return [readFilter(params, offered), set];
}

/** One quick-filter view's filter, in that view's own address. */
export function useViewFilter(view: PipelineView): [BoardFilter, (next: Partial<BoardFilter>) => void] {
  return useFilterParams(VIEW_FILTERS[view]);
}
