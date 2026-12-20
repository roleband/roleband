/* The pipeline's views are rail entries of their own (shell/NavRail), so a
 * view is reached through the rail at a bare address. Its filters come back
 * on that arrival through `useRememberedParams`, under the view's own scope,
 * kept with the person's settings (hooks/filterMemory). */

/** The address keys a view owns: the search, the quick filters and how they
 *  show, and the List's sort. A module constant, as `useRememberedParams`
 *  asks. */
export const PIPELINE_VIEW_PARAMS: readonly string[] = ["q", "only", "show", "sort", "order"];

/** The views with filters of their own, which come back on arrival. Each
 *  one's memory is a key the server must accept (`filters.pipeline-<view>:params`). */
export const PIPELINE_FILTERED_VIEWS: ReadonlySet<string> = new Set(["list", "board", "up-next", "week"]);

/** The filter-memory scope of one view. */
export const pipelineViewScope = (slug: string): string => `pipeline-${slug}`;
