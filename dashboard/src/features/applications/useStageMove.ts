import { useCallback } from "react";
import { ApiError, api, type ApplicationCard, type InterviewWrite } from "../../api";
import { errorText } from "../../api/errorText";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { useToast } from "../../ui";
import {
  applicationsMoveFailed,
  applicationsMoveUndo,
  applicationsMoved,
  applicationsUndoFailed,
} from "../../copy/gen/applications";
import { boardStage } from "./board";

type PursuitAnswer = Awaited<ReturnType<typeof api.setPursuit>>;

/** Writes one pursuit field set for a role (`useRoleWrite`). A pursuit write
 *  saves the role (server rule), so it goes through the save command with the
 *  star's own writes, in the order they were asked for. It rejects whenever
 *  the write failed: a pursuit write sets only the fields it names, so a newer
 *  write for the role never carries this one's change, and a failure behind it
 *  is still lost. Answers what the server did. */
export type PursuitWrite = (
  card: Pick<ApplicationCard, "job_id" | "starred">,
  update: Parameters<typeof api.setPursuit>[1],
) => Promise<PursuitAnswer>;

/** Takes back the move `moveId` of the role, as `card` was before it, in order
 *  with the role's other writes. */
export type MoveUndo = (card: Pick<ApplicationCard, "job_id" | "starred">, moveId: number) => Promise<unknown>;

/** Paints a role at a stage. With `was`, it is an Undo's: the role as it was. */
export type PaintStage = (jobId: number, stage: StageSlug, was?: ApplicationCard) => void;

const moved = (title: string, stage: StageSlug) => applicationsMoved({ title, stage: STAGE_LABEL[stage] });

/** A refusal that another try would only meet again: the role has moved on. */
const isFinal = (error: unknown) =>
  error instanceof ApiError && (error.code === "moved-since" || error.code === "move-not-found");

/**
 * A stage move, the same from a board card and from the application page.
 * It paints at once and the server catches up. A failed move re-reads rather
 * than restoring a remembered copy: another tab may have changed it.
 *
 * An interview the move asks for goes in the move's own write, so both land or
 * neither does. The card moves once they have, while the form is still open: a
 * failure keeps what was typed, and the form says it. Resolves true when the
 * move landed.
 *
 * Undo names the move and the engine takes it back whole, with all it did, or
 * refuses and changes nothing. An Undo that failed says why and leaves Undo to
 * press again, unless the role has moved on. `onUndo` runs as it is pressed.
 *
 * A move that landed is announced by `write` (the save command), and every
 * reader of the role reads it again; `refresh` is only for what no
 * announcement covers: a failed move and a failed Undo.
 */
export function useStageMove({ paint, refresh, said = moved, write, undoMove }: {
  paint: PaintStage;
  refresh: () => unknown;
  /** What the toast says once the move lands. */
  said?: (title: string, stage: StageSlug) => string;
  write: PursuitWrite;
  undoMove: MoveUndo;
}) {
  const { toast } = useToast();

  return useCallback(
    async (card: ApplicationCard, stage: StageSlug, interview?: InterviewWrite, onUndo?: () => void): Promise<boolean> => {
      // Networking shows as Researching, so picking Researching changes nothing.
      if (boardStage(card.stage) === stage) return true;
      const { job_id: jobId, title } = card;
      if (!interview) paint(jobId, stage);
      let moveId: number | null;
      try {
        moveId = (await write(card, { stage, ...(interview && { interview }) })).move_id;
      } catch {
        if (!interview) toast({ key: "applications", tone: "error", text: applicationsMoveFailed({ title }) });
        await refresh();
        return false;
      }
      if (interview) paint(jobId, stage);

      const undo = async (id: number) => {
        onUndo?.();
        paint(jobId, card.stage, card);
        try {
          await undoMove(card, id);
        } catch (error) {
          toast({
            key: "applications",
            tone: "error",
            text: errorText(error, applicationsUndoFailed({ title })),
            action: isFinal(error) ? undefined : { label: applicationsMoveUndo(), onClick: () => void undo(id) },
          });
          await refresh();
        }
      };
      toast({
        key: "applications",
        text: said(title, stage),
        // None where another window had made the move already: this one did nothing to take back.
        action: moveId == null ? undefined : { label: applicationsMoveUndo(), onClick: () => void undo(moveId) },
      });
      return true;
    },
    [paint, write, undoMove, refresh, toast, said],
  );
}
