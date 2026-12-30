import { useCallback } from "react";
import { useWriteQueue } from "./useWriteQueue";

/* One writer for whether a role is saved, shared by every surface that can
 * change it: the Radar's star, Compare's, the role's own, its stage (pursuing
 * saves it) and Saved's Remove and Undo.
 *
 * Writes sent the moment each is clicked race: Save then Unsave while the first
 * request waits sends PUT and DELETE together; the DELETE can land first, and
 * the PUT then leaves the role saved on the server while the screen shows it
 * unsaved. So writes for one role go one at a time in the order they were
 * asked for (`useWriteQueue`, keyed by role, its order
 * held at module scope so it crosses a navigation from one surface to another).
 *
 * Ordering fixes what the server keeps. What the SCREEN shows after a failure
 * is the second half: flipping the star back to the opposite of the click is
 * right only for the newest write. With Save, Unsave, Save queued, the first
 * failing must not unlight a star the third is about to confirm, and an older
 * failure must never undo a newer success. So a failure repaints only when no
 * newer write for the role was asked for since, and then to what the server
 * last confirmed. The ledger holding that lives only while a role has writes
 * outstanding: once they settle, the next write starts from what the screen
 * shows, which a reload has made the server's truth.
 *
 * What the rest of the app is told waits for the same ledger. A write that
 * lands while a newer one for the role is still in flight announces nothing
 * yet: every reader of the role would read it again at once, and that read can
 * be answered before the newer write lands, so the role would come back
 * without the newer change for a moment. The announcement comes once, when the
 * role's last write settles, if one of them landed or a reader dropped an
 * answer in the meantime (`holdRead`). A read already in the air when a newer
 * write is asked for is the reader's to drop: `holdRead` says the role is
 * still being written. */

interface Ledger {
  /** The saved state the server holds as far as this app knows. */
  confirmed: boolean;
  /** The sequence number of the newest write asked for. */
  latest: number;
  outstanding: number;
  /** A write of this run landed, or a reader dropped an answer during it: the
   *  run's end tells every reader of the role. */
  owed: boolean;
  /** How the run's end tells them: the latest one a write of the run gave. */
  announce?: (saved: boolean) => void;
}

const LEDGERS = new Map<number, Ledger>();

/** Called from `src/test/setup.ts` beside `resetWriteQueues()`: the ledger is
 *  module state for the same reason the queue's tails are. */
export function resetRoleSaves() {
  LEDGERS.clear();
}

/** What a write came to for its caller: it landed, or it failed while a newer
 *  write for the same role was already asked for (that one decides). A failure
 *  of the newest write rejects, after the star is repainted. */
export type SaveOutcome = "saved" | "superseded";

/** Whether a read of the role (any role, with no id) should drop its answer:
 *  true while one of its writes is in flight, so the answer may predate it and
 *  would undo what the screen painted. The run's end then announces, and the
 *  reader reads again. */
export function holdRead(jobId?: number): boolean {
  const held = jobId === undefined ? [...LEDGERS.values()] : [LEDGERS.get(jobId)].filter((one) => one !== undefined);
  for (const ledger of held) ledger.owed = true;
  return held.length > 0;
}

export interface RoleSave<T> {
  jobId: number;
  /** Whether the screen shows the role saved before this write. */
  was: boolean;
  /** Whether the role is saved once this write lands. */
  next: boolean;
  /** Paint the role saved or not: with `next` at once, and with the server's
   *  state if this write fails while it is still the newest. */
  show: (saved: boolean) => void;
  send: () => Promise<T>;
  /** Whether the role is saved now, by the answer, where only the server can
   *  tell. Left out, a write that landed left it at `next`. */
  holds?: (answer: T) => boolean;
  /** Tells every reader of the role, with the saved state the server holds,
   *  once the role's writes have all settled (see the head of this file). */
  announce?: (saved: boolean) => void;
}

export function useRoleSaves() {
  const { keyed } = useWriteQueue("role-saves");

  return useCallback(
    <T>({ jobId, was, next, show, send, holds, announce }: RoleSave<T>): Promise<SaveOutcome> => {
      let ledger = LEDGERS.get(jobId);
      if (!ledger) {
        ledger = { confirmed: was, latest: 0, outstanding: 0, owed: false };
        LEDGERS.set(jobId, ledger);
      }
      const entry = ledger;
      const own = ++entry.latest;
      entry.outstanding += 1;
      if (announce) entry.announce = announce;
      show(next);
      const settle = () => {
        entry.outstanding -= 1;
        if (entry.outstanding > 0) return;
        if (LEDGERS.get(jobId) === entry) LEDGERS.delete(jobId);
        if (entry.owed) entry.announce?.(entry.confirmed);
      };
      return keyed(String(jobId), send).then(
        (answer): SaveOutcome => {
          entry.confirmed = holds ? holds(answer) : next;
          if (entry.confirmed !== next && entry.latest === own) show(entry.confirmed);
          entry.owed = true;
          settle();
          return "saved";
        },
        (error: unknown): SaveOutcome => {
          const newest = entry.latest === own;
          if (newest) show(entry.confirmed);
          settle();
          if (newest) throw error;
          return "superseded";
        },
      );
    },
    [keyed],
  );
}
