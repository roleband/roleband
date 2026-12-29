import { useCallback } from "react";
import { api, isNotFound, type ApplicationCard, type InterviewWrite } from "../../api";
import { errorText } from "../../api/errorText";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { useToast } from "../../ui";
import {
  applicationsMoveFailed,
  applicationsMoveFailedInterviewKept,
  applicationsMoveUndo,
  applicationsMoved,
  applicationsUndoFailed,
} from "../../copy/gen/applications";
import { boardStage } from "./board";

/** Writes one pursuit field set for a role (`useRoleWrite`). A pursuit write
 *  saves the role (server rule), so it goes through the save command with the
 *  star's own writes, in the order they were asked for. It rejects whenever
 *  the write failed: a pursuit write sets only the fields it names, so a newer
 *  write for the role never carries this one's change, and a failure behind it
 *  is still lost. `first` runs in the same turn, ahead of the write: when it
 *  fails, nothing is written. Answers what the server did. */
export type PursuitWrite = (
  card: Pick<ApplicationCard, "job_id" | "starred">,
  update: Parameters<typeof api.setPursuit>[1],
  first?: () => Promise<unknown>,
) => ReturnType<typeof api.setPursuit>;

/** Opens a step again. One that is gone has nothing to open. */
const reopen = async (jobId: number, stepId: number) => {
  await api.updateStep(jobId, stepId, { done: false }).catch((error: unknown) => {
    if (!isNotFound(error)) throw error;
  });
};

const moved = (title: string, stage: StageSlug) => applicationsMoved({ title, stage: STAGE_LABEL[stage] });

/**
 * A stage move, the same from a board card and from the application page.
 * It paints at once and the server catches up. Undo is one move back, and
 * takes back what the move did with it: the interview it added, the send of
 * the role's drafts and the tick of its Tailor your CV step (decision 0047). A
 * failed move re-reads rather
 * than restoring a remembered copy: another tab may have changed it.
 *
 * An interview the move asks for is saved first, while its form is still
 * open: if it fails nothing has changed, and the form keeps what was typed
 * and says so. The card moves once the interview is in. Resolves true when
 * the move landed.
 *
 * A move that landed is announced by `write` (the save command), and every
 * reader of the role reads it again; `refresh` is only for what no
 * announcement covers: a failed move, a failed Undo, an interview taken back.
 */
export function useStageMove({ paint, refresh, said = moved, write }: {
  paint: (jobId: number, stage: StageSlug) => void;
  refresh: () => unknown;
  /** What the toast says once the move lands. */
  said?: (title: string, stage: StageSlug) => string;
  write: PursuitWrite;
}) {
  const { toast } = useToast();

  return useCallback(
    async (card: ApplicationCard, stage: StageSlug, interview?: InterviewWrite): Promise<boolean> => {
      // Networking shows as Researching, so picking Researching changes nothing.
      if (boardStage(card.stage) === stage) return true;
      const from = card.stage;
      const title = card.title;
      let added: number | null = null;
      if (interview) {
        try {
          added = (await api.addInterview(card.job_id, interview)).interview.id;
        } catch {
          return false;
        }
      }
      paint(card.job_id, stage);
      let did: Awaited<ReturnType<PursuitWrite>>;
      try {
        did = await write(card, { stage });
      } catch {
        // The form that asked for the interview says the failure itself,
        // unless the interview it saved could not be taken back: then the
        // person is told it is there, so a second try does not add another
        // without them knowing.
        if (added == null) toast({ key: "applications", tone: "error", text: applicationsMoveFailed({ title }) });
        else {
          await api.deleteInterview(card.job_id, added).catch(() => {
            toast({ key: "applications", tone: "error", text: applicationsMoveFailedInterviewKept({ title }) });
          });
        }
        await refresh();
        return false;
      }
      toast({
        key: "applications",
        text: said(title, stage),
        action: {
          label: applicationsMoveUndo(),
          onClick: () => {
            paint(card.job_id, from);
            // What the move did is taken back ahead of the move back: a
            // refusal (a newer draft is held) then leaves the role applied to
            // with what it sent, never back before applying with its drafts
            // gone or its step still ticked.
            const { submission_id: sent, ticked_step_id: ticked } = did;
            const takeBack = async () => {
              if (sent != null) await api.takeBack(card.job_id, sent);
              if (ticked != null) await reopen(card.job_id, ticked);
            };
            // The interview goes only once the move back has landed; a move
            // back that failed rejects, and the interview stays.
            void write(card, { stage: from }, takeBack)
              .then(async (back) => {
                // A move back to a stage after applying ticks the step, as
                // any move into one does.
                const again = back.ticked_step_id;
                if (added == null && again == null) return;
                if (again != null) await reopen(card.job_id, again);
                if (added != null) await api.deleteInterview(card.job_id, added);
                await refresh();
              })
              .catch((error: unknown) => {
                toast({ key: "applications", tone: "error", text: errorText(error, applicationsUndoFailed({ title })) });
                return refresh();
              });
          },
        },
      });
      return true;
    },
    [paint, write, refresh, toast, said],
  );
}
