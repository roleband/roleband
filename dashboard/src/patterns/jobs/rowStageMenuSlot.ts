import { createContext, type ComponentType } from "react";
import type { Job } from "../../api";

/** What a row's stage menu paints on its row ahead of the write: whether the
 *  role is saved, and the stage it stands at in the pipeline. */
export type RowPaint = Partial<Pick<Job, "is_favorite" | "pipeline_stage">>;

export interface RowStageMenuProps {
  job: Job;
  /** The row's star: the menu opens under it and gives focus back to it. */
  anchor: HTMLElement;
  onClose: () => void;
  paint: (jobId: number, patch: RowPaint) => void;
  /** Reads the list again after a write for this role failed: the row then
   *  shows what the server holds, and drops what was painted for it. */
  reread: (jobId: number) => void;
}

/** The pipeline's stage menu, as a lit star on a list row opens it. The app
 *  provides it, so a list reaches the pipeline's menu without importing it. */
export const RowStageMenuSlot = createContext<ComponentType<RowStageMenuProps> | null>(null);
