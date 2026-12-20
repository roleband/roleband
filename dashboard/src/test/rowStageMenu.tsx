import type { ReactNode } from "react";
import { useRoleSaves } from "../hooks/useRoleSaves";
import { RowStageMenuSlot, type RowStageMenuProps } from "../patterns/jobs/rowStageMenuSlot";
import { Button } from "../ui";
import { msg } from "./msg";

/** The stand-in menu's move to Researching that the server refuses. */
export const REFUSED_MOVE = "Researching, refused";

/** The stand-in menu's move to Interviewing, whose write stays in flight
 *  until the case calls `landSentMove`. */
export const SENT_MOVE = "Interviewing, sent";

/** The stand-in menu's word that an older write for the role failed: the
 *  list reads again, with nothing painted. */
export const OLDER_WRITE_FAILED = "An older write failed";

let landSent: () => void = () => undefined;
/** Lands the write `SENT_MOVE` sent. */
export const landSentMove = () => landSent();

/** The name the stand-in menu goes by, for a role's title. */
export const rowMenuName = (title: string) => `Stage menu for ${title}`;

/** A stand-in for the pipeline's row menu, which
 *  `features/applications/RowStageMenu.test.tsx` covers: it says which role and
 *  which star opened it, and its Remove paints the row as the real one does. */
function StandInRowStageMenu({ job, anchor, onClose, paint, reread }: RowStageMenuProps) {
  const saveRole = useRoleSaves();
  return (
    <div role="dialog" aria-label={rowMenuName(job.title)} data-opened-by={anchor.getAttribute("aria-label") ?? ""}>
      {/* A move the server refuses: painted first, then the list reads again. */}
      <Button
        onClick={() => {
          paint(job.id, { pipeline_stage: "researching" });
          reread(job.id);
        }}
      >
        {REFUSED_MOVE}
      </Button>
      {/* A move whose write is still in flight, through the app's save ledger. */}
      <Button
        onClick={() => {
          paint(job.id, { pipeline_stage: "interviewing" });
          void saveRole({
            jobId: job.id, was: true, next: true, show: () => undefined,
            send: () => new Promise<void>((resolve) => { landSent = resolve; }),
          });
        }}
      >
        {SENT_MOVE}
      </Button>
      <Button onClick={() => reread(job.id)}>{OLDER_WRITE_FAILED}</Button>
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
