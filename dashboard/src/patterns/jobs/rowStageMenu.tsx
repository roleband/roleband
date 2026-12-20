import { Suspense, useCallback, useContext, useState, type ReactNode } from "react";
import type { Job } from "../../api";
import { RowStageMenuSlot, type RowStageMenuProps } from "./rowStageMenuSlot";

export type { RowPaint, RowStageMenuProps } from "./rowStageMenuSlot";

/**
 * A list's one stage menu, for the row whose lit star opened it. `open` says
 * whether it took the press: it does for a saved role when the app provides
 * the menu, and the list saves the role itself otherwise.
 */
export function useRowStageMenu({ find, paint, reread }: {
  /** The row as the list draws it now, painted changes included. */
  find: (jobId: number) => Job | undefined;
  paint: RowStageMenuProps["paint"];
  reread: () => void;
}): {
  open: (job: Job, star: HTMLElement | null) => boolean;
  /** The role whose menu is open. */
  openFor: number | null;
  menu: ReactNode;
} {
  const Menu = useContext(RowStageMenuSlot);
  const [at, setAt] = useState<{ jobId: number; anchor: HTMLElement } | null>(null);
  const open = useCallback(
    (job: Job, star: HTMLElement | null) => {
      if (Menu == null || !job.is_favorite || star == null) return false;
      setAt((current) => (current?.jobId === job.id ? null : { jobId: job.id, anchor: star }));
      return true;
    },
    [Menu],
  );
  const close = useCallback(() => setAt(null), []);
  const job = at ? find(at.jobId) : undefined;
  const menu = Menu != null && at != null && job != null && (
    <Suspense fallback={null}>
      <Menu job={job} anchor={at.anchor} onClose={close} paint={paint} reread={reread} />
    </Suspense>
  );
  return { open, openFor: at?.jobId ?? null, menu: menu || null };
}
