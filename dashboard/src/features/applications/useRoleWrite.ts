import { useCallback } from "react";
import { api, type ApplicationCard, type Job } from "../../api";
import { useSaveCommand } from "../../context/useSaveCommand";
import type { MoveUndo, PursuitWrite } from "./useStageMove";

export type RoleWrite = (
  target: Pick<ApplicationCard, "job_id" | "starred">,
  send: () => Promise<unknown>,
) => Promise<void>;

/** A role's pursuit as its posting carries it. */
export type PostingPursuit = NonNullable<Job["pursuit"]>;

/**
 * Every write to a role's pursuit, from the board and from the posting: it
 * goes through the save command, one at a time per role and in the order
 * asked for, and a write that landed is announced, so every reader of the
 * role (the board, the posting, an application page) reads it again. It
 * rejects whenever the write did not land: a failure, or one behind a newer
 * write for the role, whose change a pursuit write never carries.
 *
 * `show` paints the role's star as the write asks and as the server answers;
 * `failed` runs after every write that did not land, the one behind a newer
 * write included, for what the screen painted ahead: the newer write may not
 * touch what this one painted. `wrote` is told the pursuit as a pursuit write
 * left it.
 *
 * `undoMove` is the one write here that can leave the role unsaved: undone, a
 * move that saved it takes the star back, unless something was put on the role
 * since, which the engine alone knows.
 */
export function useRoleWrite({ show, failed, wrote }: {
  show?: (jobId: number, saved: boolean) => void;
  failed?: (jobId: number) => void;
  wrote?: (pursuit: PostingPursuit) => void;
} = {}): { writeRole: RoleWrite; write: PursuitWrite; undoMove: MoveUndo } {
  const saveRole = useSaveCommand();
  const inOrder = useCallback(
    async <T,>(jobId: number, was: boolean, next: boolean, send: () => Promise<T>, holds?: (answer: T) => boolean) => {
      const { outcome } = await saveRole({
        jobId,
        was,
        next,
        show: (saved) => show?.(jobId, saved),
        send,
        holds,
      }).catch((error: unknown) => {
        failed?.(jobId);
        throw error;
      });
      if (outcome !== "saved") {
        failed?.(jobId);
        throw new Error("The pursuit write failed behind a newer write for the role.");
      }
    },
    [saveRole, show, failed],
  );
  const writeRole = useCallback<RoleWrite>(
    (target, send) => inOrder(target.job_id, target.starred, true, send),
    [inOrder],
  );
  const write = useCallback<PursuitWrite>(
    async (target, update) => {
      let answer!: Awaited<ReturnType<typeof api.setPursuit>>;
      await writeRole(target, async () => {
        answer = await api.setPursuit(target.job_id, update);
        wrote?.(answer.pursuit);
      });
      return answer;
    },
    [writeRole, wrote],
  );
  const undoMove = useCallback<MoveUndo>(
    async (target, moveId) => {
      // The refusal itself, also behind a newer write for the role: it says
      // whether another try could land.
      let refused: unknown;
      const send = () => api.undoMove(target.job_id, moveId).catch((error: unknown) => {
        refused = error;
        throw error;
      });
      await inOrder(target.job_id, true, target.starred, send, (undone) => undone.is_favorite)
        .catch((error: unknown) => { throw refused ?? error; });
    },
    [inOrder],
  );
  return { writeRole, write, undoMove };
}
