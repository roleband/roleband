import { useCallback } from "react";
import { ApiError } from "../../api";
import { errorText } from "../../api/errorText";
import { useToast } from "../../ui";
import { applicationsChangeFailed, applicationsCvChanged, applicationsMoveUndo, applicationsUpnextUndoFailed } from "../../copy/gen/applications";

/** One change a person makes to a role in a click. */
export interface QuickChange {
  jobId: number;
  title: string;
  /** Paints the change ahead of the write; the surface decides where (the
   *  board's card, the posting's application). */
  paint?: () => void;
  send: () => Promise<unknown>;
  /** What the toast's Undo does. With `text`, the change is offered back. */
  undo?: () => Promise<unknown>;
  /** What the toast says once the write landed; none, no toast. */
  text?: string;
  /** What a refusal says that must not be tried again as it stands; none, the
   *  toast asks to try again. */
  refused?: (error: unknown) => string | undefined;
}

/** A tick of Review your CV names the draft the page was read with. Refused,
 *  that draft no longer waits, and the page is read again: the same tick would
 *  now choose one the person has not read. */
export const cvChanged = (title: string) => (error: unknown): string | undefined =>
  error instanceof ApiError && error.code === "document-not-found" ? applicationsCvChanged({ title }) : undefined;

/**
 * The write, toast and Undo every one-click change shares, on the board and
 * on the posting. A failure says so and reads again rather than restoring a
 * remembered copy, since another surface may have changed the role; a failed
 * Undo says so and reads again. A write that landed reads nothing here: the
 * write path that sent it announces it, and every reader of the role follows.
 * `reread` is told the role the change was made on, so a surface that has
 * moved on to another role reads nothing.
 *
 * Resolves true when the write landed.
 */
export function useQuickChange(reread: (jobId: number) => unknown) {
  const { toast } = useToast();
  return useCallback(
    async ({ jobId, title, paint, send, undo, text, refused }: QuickChange): Promise<boolean> => {
      paint?.();
      try {
        await send();
      } catch (error) {
        toast({ key: "applications", tone: "error", text: refused?.(error) ?? applicationsChangeFailed({ title }) });
        await reread(jobId);
        return false;
      }
      if (undo && text) {
        toast({
          key: "applications",
          text,
          action: {
            label: applicationsMoveUndo(),
            onClick: () => {
              void undo().catch((error: unknown) => {
                toast({ key: "applications", tone: "error", text: errorText(error, applicationsUpnextUndoFailed({ title })) });
                return reread(jobId);
              });
            },
          },
        });
      }
      return true;
    },
    [reread, toast],
  );
}
