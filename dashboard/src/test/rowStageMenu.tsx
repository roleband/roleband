import type { ReactNode } from "react";
import { RowStageMenuSlot, type RowStageMenuProps } from "../patterns/jobs/rowStageMenuSlot";
import { Button } from "../ui";
import { msg } from "./msg";

/** The name the stand-in menu goes by, for a role's title. */
export const rowMenuName = (title: string) => `Stage menu for ${title}`;

/** A stand-in for the pipeline's row menu, which
 *  `features/applications/RowStageMenu.test.tsx` covers: it says which role and
 *  which star opened it, and its Remove paints the row as the real one does. */
function StandInRowStageMenu({ job, anchor, onClose, paint }: RowStageMenuProps) {
  return (
    <div role="dialog" aria-label={rowMenuName(job.title)} data-opened-by={anchor.getAttribute("aria-label") ?? ""}>
      <Button
        onClick={() => {
          onClose();
          paint(job.id, { is_favorite: false, pipeline_stage: null });
        }}
      >
        {msg("applications-menu-remove")}
      </Button>
    </div>
  );
}

/** Renders `children` where the app offers the row stage menu. */
export function WithRowStageMenu({ children }: { children: ReactNode }) {
  return <RowStageMenuSlot.Provider value={StandInRowStageMenu}>{children}</RowStageMenuSlot.Provider>;
}
