import { useCallback } from "react";
import { api, isNotFound, type ApplicationCard, type InterviewWrite } from "../../api";
import { errorText } from "../../api/errorText";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { useToast } from "../../ui";
import {
  applicationsChangeFailed,
  applicationsMoveFailed,
  applicationsMoveFailedInterviewKept,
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
 *  is still lost. `around` is given the write to run, with what belongs to the
 *  same turn before and after it. Answers what the server did. */
export type PursuitWrite = (
  card: Pick<ApplicationCard, "job_id" | "starred">,
  update: Parameters<typeof api.setPursuit>[1],
  around?: (send: () => Promise<PursuitAnswer>) => Promise<PursuitAnswer>,
) => Promise<PursuitAnswer>;

/** Whether `undone` changed anything: what is gone already has nothing to undo. */
const unlessGone = (undone: Promise<unknown>): Promise<boolean> =>
  undone.then(() => true, (error: unknown) => {
    if (!isNotFound(error)) throw error;
    return false;
  });
/** Makes the drafts a move sent drafts again. */
const takeBack = async (jobId: number, sent: number | null) =>
  sent != null && await unlessGone(api.takeBack(jobId, sent));
/** Opens the step a move ticked. */
const reopen = async (jobId: number, ticked: number | null) =>
  ticked != null && await unlessGone(api.updateStep(jobId, ticked, { done: false }));

const moved = (title: string, stage: StageSlug) => applicationsMoved({ title, stage: STAGE_LABEL[stage] });

/**
 * A stage move, the same from a board card and from the application page.
 * It paints at once and the server catches up. Undo is one move back, and
 * takes back what the move did with it: the interview it added, the send of
 * the role's drafts and the tick of its CV step (decision 0047).
 * A failed move re-reads rather than restoring a remembered copy: another tab
 * may have changed it.
 *
 * An interview the move asks for is saved first, while its form is still
 * open: if it fails nothing has changed, and the form keeps what was typed
 * and says so. The card moves once the interview is in. Resolves true when
 * the move landed. `undoMove` is the whole Undo of a move that did more than
 * change the stage, in place of the one here.
 *
 * A move that landed is announced by `write` (the save command), and every
 * reader of the role reads it again; `refresh` is only for what no
 * announcement covers: a failed move and a failed Undo.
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
    async (card: ApplicationCard, stage: StageSlug, interview?: InterviewWrite, undoMove?: () => Promise<unknown>): Promise<boolean> => {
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
      let did: PursuitAnswer;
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
            const jobId = card.job_id;
            const failed = (error: unknown, words: string) => {
              toast({ key: "applications", tone: "error", text: errorText(error, words) });
              return refresh();
            };
            if (undoMove) {
              void undoMove().catch((error: unknown) => failed(error, applicationsUndoFailed({ title })));
              return;
            }
            paint(jobId, from);
            let left: { error: unknown } | null = null;
            const undo = async (moveBack: () => Promise<PursuitAnswer>) => {
              // What the move did is taken back ahead of the move back: a
              // refusal (a newer draft is held) then leaves the role applied
              // to with what it sent, never back before applying with its
              // drafts gone or its step still ticked.
              const unsent = await takeBack(jobId, did.submission_id);
              let opened = false;
              let back: PursuitAnswer;
              try {
                opened = await reopen(jobId, did.ticked_step_id);
                back = await moveBack();
              } catch (error) {
                // A role still where the move put it gets its tick and its send
                // again. The role says where it is: a move back whose answer
                // was lost did land.
                const now = opened || unsent ? await api.application(jobId).catch(() => null) : null;
                if (now && now.application.stage !== from) {
                  if (opened) await api.updateStep(jobId, did.ticked_step_id!, { done: true }).catch(() => undefined);
                  if (unsent) await api.sendDrafts(jobId).catch(() => undefined);
                }
                throw error;
              }
              // The role is back. A move back into an applied stage sends the
              // drafts and ticks the step, as any move into one does: neither
              // is the person's. The interview goes only now, so a move back
              // that failed keeps it.
              try {
                await takeBack(jobId, back.submission_id);
                await reopen(jobId, back.ticked_step_id);
                if (added != null) await api.deleteInterview(jobId, added);
              } catch (error) {
                left = { error };
              }
              return back;
            };
            void write(card, { stage: from }, undo).then(
              () => left && failed(left.error, applicationsChangeFailed({ title })),
              (error: unknown) => failed(error, applicationsUndoFailed({ title })),
            );
          },
        },
      });
      return true;
    },
    [paint, write, refresh, toast, said],
  );
}
