import { useCallback, useRef } from "react";
import { api, type ApplicationBoard, type ApplicationCard, type ApplicationCardInterview, type ApplicationStep, type InterviewUpdate } from "../../api";
import { useJobWorkspace } from "../../context/JobWorkspace";
import { useSaveCommand } from "../../context/useSaveCommand";
import type { StageSlug } from "../../copy/vocabulary";
import { useAsyncResource, useRefetchOn } from "../../hooks/useAsyncResource";
import { holdRead } from "../../hooks/useRoleSaves";
import { useHideRole } from "../../patterns/jobs/useHideRole";
import { useToast } from "../../ui";
import {
  applicationsChangeFailed,
  applicationsMoveUndo,
  applicationsRemoveFailed,
  applicationsRemoved,
  applicationsListHidden,
  applicationsUndoFailed,
  applicationsUpnextDone,
  applicationsUpnextOutcomeSet,
} from "../../copy/gen/applications";
import { movedCard, unmovedCard, withoutStep } from "./board";
import { OUTCOME_LABEL } from "./interviewWords";
import { cvChanged, useQuickChange } from "./useQuickChange";
import { useRoleWrite } from "./useRoleWrite";
import { useStageMove, type PaintStage } from "./useStageMove";
import { stepWords } from "./stepWords";

type Outcome = NonNullable<InterviewUpdate["outcome"]>;

/**
 * The board's state: every application, and the things a card can be asked to
 * do from it: move to another stage, tick a next step, say how a round went,
 * or leave the pipeline.
 *
 * Every write goes through the save command, one at a time per role and in
 * the order asked for, as the posting's do; a write that landed is announced,
 * and this re-reads the board on every announcement, whichever surface sent
 * it. A move is `useStageMove`, the same as the application page's. Leaving
 * the pipeline removes the star; Hide also records the verdict on the
 * posting, as Radar's does. `said` words the move's toast, so the board can
 * say a card left for a column it hides.
 */
export function useBoardController({ said }: { said?: (title: string, stage: StageSlug) => string } = {}) {
  const { favVersion } = useJobWorkspace();
  const { toast } = useToast();
  const saveRole = useSaveCommand();
  const { hide } = useHideRole("applications");

  // A read answered while a write to any role is in flight may undo what the
  // board painted for it: that role's last write reads the board again.
  const board = useAsyncResource<ApplicationBoard>((signal) => api.applications(signal), [], { hold: () => holdRead() });
  const { mutate, refresh } = board;
  // A star, a stage or a step set on any surface changes the board.
  useRefetchOn(favVersion, refresh);

  const paint = useCallback<PaintStage>(
    (jobId, stage, was) => {
      const now = new Date().toISOString();
      mutate((current) => current && {
        applications: current.applications.map((card) =>
          card.job_id === jobId ? (was ? unmovedCard(card, was) : movedCard(card, stage, now)) : card,
        ),
      });
    },
    [mutate],
  );

  const reread = useCallback(() => refresh({ preserveData: true }), [refresh]);
  const { writeRole, write, undoMove } = useRoleWrite();
  const move = useStageMove({ paint, refresh: reread, said, write, undoMove });
  const change = useQuickChange(reread);

  const patch = useCallback(
    (jobId: number, changed: Partial<ApplicationCard>) =>
      mutate((current) => current && {
        applications: current.applications.map((card) => (card.job_id === jobId ? { ...card, ...changed } : card)),
      }),
    [mutate],
  );

  const drop = useCallback(
    (jobId: number) => mutate((current) => current && {
      applications: current.applications.filter((other) => other.job_id !== jobId),
    }),
    [mutate],
  );

  const cards = useRef<readonly ApplicationCard[]>([]);
  cards.current = board.data?.applications ?? [];
  /** `drop` taken back, from what the screen held: the server that refused the
   *  write may refuse the read that follows too. */
  const putBack = useCallback(
    (card: ApplicationCard, at: number) => mutate((current) => {
      if (!current || current.applications.some((other) => other.job_id === card.job_id)) return current;
      const applications = [...current.applications];
      applications.splice(at === -1 ? applications.length : at, 0, card);
      return { applications };
    }),
    [mutate],
  );

  /** A next step is done: its row leaves Up next, and the card's next step
   *  is the soonest of the rest. Undo opens it again. Review your CV, ticked
   *  here, chooses the CV that waited as the card was read, and names it: the
   *  engine refuses one another draft has replaced. */
  const finishStep = useCallback(
    (card: ApplicationCard, step: ApplicationStep) =>
      void change({
        jobId: card.job_id,
        title: card.title,
        paint: () => patch(card.job_id, withoutStep(card, step.id)),
        send: () => writeRole(card, () => api.updateStep(
          card.job_id, step.id, { done: true, ...(step.kind === "review_cv" ? { choose_draft: card.cv_to_review } : {}) },
        )),
        undo: () => writeRole(card, () => api.updateStep(card.job_id, step.id, { done: false })),
        text: applicationsUpnextDone({ step: stepWords(step) }),
        refused: cvChanged(card.title),
      }),
    [change, patch, writeRole],
  );

  /** How a round went. The round leaves the ones waiting for an outcome; the
   *  read that follows brings any earlier one that still waits. A round a
   *  card names has no outcome yet, which is what Undo puts back. */
  const setOutcome = useCallback(
    (card: ApplicationCard, interview: ApplicationCardInterview, outcome: Outcome) => {
      const was: InterviewUpdate["outcome"] = null;
      void change({
        jobId: card.job_id,
        title: card.title,
        paint: () => patch(card.job_id, { awaiting_outcome: null }),
        send: () => writeRole(card, () => api.updateInterview(card.job_id, interview.id, { outcome })),
        undo: () => writeRole(card, () => api.updateInterview(card.job_id, interview.id, { outcome: was })),
        text: applicationsUpnextOutcomeSet({ label: interview.label, outcome: OUTCOME_LABEL[outcome]() }),
      });
    },
    [change, patch, writeRole],
  );

  /** Takes a role off the board at any stage. The server keeps everything it
   *  holds; Undo puts it back at the stage it left. */
  const remove = useCallback(
    (card: ApplicationCard) => {
      const { job_id: jobId, title } = card;
      saveRole({
        jobId, was: true, next: false,
        show: (on) => (on ? void reread() : drop(jobId)),
        send: () => api.setFavorite(jobId, false),
      })
        .then(({ outcome }) => {
          if (outcome !== "saved") return;
          toast({
            key: "applications",
            text: applicationsRemoved({ title }),
            action: {
              label: applicationsMoveUndo(),
              onClick: () => {
                saveRole({
                  jobId, was: false, next: true, show: () => undefined,
                  send: () => api.setFavorite(jobId, true, { restore: true }),
                }).catch(() => {
                  toast({ key: "applications", tone: "error", text: applicationsUndoFailed({ title }) });
                  return reread();
                });
              },
            },
          });
        })
        .catch(() => {
          toast({ key: "applications", tone: "error", text: applicationsRemoveFailed({ title }) });
        });
    },
    [drop, reread, saveRole, toast],
  );

  /** Hide on a role in Considering: the posting is marked, as on Radar,
   *  and the role leaves the pipeline, in one write in order with the role's
   *  others. One Undo takes back both. A failure part way puts back what was
   *  done and reads again. */
  const dismiss = useCallback(
    (card: ApplicationCard) => {
      const { job_id: jobId, title } = card;
      const at = cards.current.findIndex((shown) => shown.job_id === jobId);
      hide({
        jobId,
        hide: async () => {
          const { outcome } = await saveRole({
            jobId, was: true, next: false,
            show: (on) => (on ? putBack(card, at) : drop(jobId)),
            send: async () => {
              await api.dismissJob(jobId);
              try {
                await api.setFavorite(jobId, false);
              } catch (error) {
                await api.undismissJob(jobId).catch(() => undefined);
                throw error;
              }
            },
          });
          return outcome;
        },
        restore: async () => {
          const { outcome } = await saveRole({
            jobId, was: false, next: true, show: () => undefined,
            send: async () => {
              await api.undismissJob(jobId);
              try {
                await api.setFavorite(jobId, true, { restore: true });
              } catch (error) {
                await api.dismissJob(jobId).catch(() => undefined);
                throw error;
              }
            },
          });
          return outcome;
        },
        refused: () => void reread(),
        back: { text: applicationsListHidden({ title }), undo: applicationsMoveUndo() },
        failed: { hide: applicationsChangeFailed({ title }), restore: applicationsUndoFailed({ title }) },
      });
    },
    [drop, hide, putBack, reread, saveRole],
  );

  return {
    cards: board.data?.applications ?? [],
    resource: board,
    move,
    remove,
    dismiss,
    finishStep,
    setOutcome,
  };
}
