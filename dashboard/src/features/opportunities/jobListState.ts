import type { Job, JobList } from "../../api";

/** Exact rows and related rows are distinct arrays in one response. */
export function patchJob(list: JobList, id: number, patch: Partial<Job>): JobList {
  return {
    ...list,
    items: list.items.map((job) => job.id === id ? { ...job, ...patch } : job),
    related_items: list.related_items?.map((job) => job.id === id ? { ...job, ...patch } : job),
  };
}

/** Where a row sat: before this row (null = it was last) of this section. */
export interface Seam {
  beforeId: number | null;
  /** The row above it, for when the one below has left too; absent for the
   *  section's first row. */
  afterId?: number;
  section: "items" | "related_items";
}

/** The seam a row will leave: the ids of the rows beside it, in its section. */
export function seamFor(list: JobList | null, id: number): Seam {
  for (const section of ["items", "related_items"] as const) {
    const rows = list?.[section] ?? [];
    const i = rows.findIndex((job) => job.id === id);
    if (i !== -1) return { section, beforeId: rows[i + 1]?.id ?? null, afterId: rows[i - 1]?.id };
  }
  return { section: "items", beforeId: null };
}

/** A level the Board places: anything but "none" (states no level) and
 * "unmapped" (states one we cannot place). A null basis is placed by its band. */
function isPlaced(job: Job): boolean {
  return job.level_basis !== "none" && job.level_basis !== "unmapped";
}

/** Only decrement the section that actually loses a row. A repeated/stale
 * removal must not consume another related role's count. Best fit's
 * `placed_total` is an index into the exact rows: a dismissed
 * placed row leaves that group too, or the "Level not placed" head draws one
 * row late and its count one short. */
export function removeJob(list: JobList, id: number): JobList {
  const removed = list.items.find((job) => job.id === id);
  const primary = removed != null;
  const related = list.related_items?.some((job) => job.id === id);
  return {
    ...list,
    items: list.items.filter((job) => job.id !== id),
    related_items: list.related_items?.filter((job) => job.id !== id),
    total: primary ? Math.max(0, list.total - 1) : list.total,
    placed_total: primary && list.placed_total != null && isPlaced(removed)
      ? Math.max(0, list.placed_total - 1) : list.placed_total,
    related_total: related && list.related_total != null
      ? Math.max(0, list.related_total - 1) : list.related_total,
  };
}

/** `removeJob` taken back: the row at its seam, counted again in the section
 * and group it left. A list that already holds the row is left alone. */
export function putBackJob(list: JobList, job: Job, { section, beforeId, afterId }: Seam): JobList {
  const rows = list[section] ?? [];
  if (rows.some((row) => row.id === job.id)) return list;
  const below = beforeId === null ? rows.length : rows.findIndex((row) => row.id === beforeId);
  const above = afterId === undefined ? -1 : rows.findIndex((row) => row.id === afterId);
  // With neither neighbour left it goes last, unless it was the first.
  const at = below !== -1 ? below : above !== -1 ? above + 1 : afterId === undefined ? 0 : rows.length;
  const next = [...rows];
  next.splice(at, 0, { ...job, posting_reality: job.posting_reality ?? null });
  if (section === "related_items") {
    return { ...list, related_items: next, related_total: list.related_total != null ? list.related_total + 1 : list.related_total };
  }
  return {
    ...list,
    items: next,
    total: list.total + 1,
    placed_total: list.placed_total != null && isPlaced(job) ? list.placed_total + 1 : list.placed_total,
  };
}
