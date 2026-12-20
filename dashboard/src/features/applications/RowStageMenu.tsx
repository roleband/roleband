import { Suspense, lazy, useCallback, useMemo, useState } from "react";
import type { InterviewWrite } from "../../api";
import type { StageSlug } from "../../copy/vocabulary";
import { applicationsMenuRemove, applicationsStageMenuLabel } from "../../copy/gen/applications";
import type { RowStageMenuProps } from "../../patterns/jobs/rowStageMenu";
import { MenuItem } from "../../ui";
import { StageMenu } from "./StageMenu";
import { usePostingApplication } from "./usePostingApplication";

const InterviewDialog = lazy(() => import("./InterviewDialogLazy"));

/**
 * The role page's stage menu on a list row, opened by the row's lit star: the
 * same stages, endings and Remove from pipeline, and the same move, with its
 * Undo. Mounted only while it is open; what it paints goes to the row.
 */
export default function RowStageMenu({ job, anchor, onClose, paint, reread }: RowStageMenuProps) {
  const jobId = job.id;
  const showSaved = useCallback(
    (on: boolean) => paint(jobId, on ? { is_favorite: true } : { is_favorite: false, pipeline_stage: null }),
    [jobId, paint],
  );
  const paintPosting = useCallback((stage: StageSlug) => paint(jobId, { pipeline_stage: stage }), [jobId, paint]);
  // The row's stage is the one the list paints; a row read from the role's
  // detail (Compare) also carries a pursuit, which no move here repaints.
  const row = useMemo(() => ({ ...job, pursuit: undefined }), [job]);
  const rereadPosting = useCallback(() => reread(jobId), [reread, jobId]);
  const { card, move, remove } = usePostingApplication(row, { showSaved, paintPosting, rereadPosting });
  const [asking, setAsking] = useState(false);
  if (!card) return null;

  const choose = (stage: StageSlug) => {
    // Interviewing asks for the interview's date first, as everywhere in the pipeline.
    if (stage === "interviewing" && card.stage !== "interviewing") {
      setAsking(true);
      return;
    }
    onClose();
    void move(card, stage);
  };
  const submitInterview = async (interview: InterviewWrite) => {
    const moved = await move(card, "interviewing", interview);
    if (moved) onClose();
    return moved;
  };

  return (
    <>
      <StageMenu
        current={card.stage}
        endedAt={card.ended_at_stage}
        label={applicationsStageMenuLabel({ title: card.title })}
        anchor={anchor}
        align="end"
        isOpen={!asking}
        onClose={onClose}
        onMove={choose}
      >
        <MenuItem
          onSelect={() => {
            onClose();
            remove();
          }}
        >
          {applicationsMenuRemove()}
        </MenuItem>
      </StageMenu>
      {asking && (
        <Suspense fallback={null}>
          <InterviewDialog card={card} moving onCancel={onClose} onSubmit={submitInterview} />
        </Suspense>
      )}
    </>
  );
}
