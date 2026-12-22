import { useMemo } from "react";
import { useToast } from "../../ui";

/* Hide and its way back, the one command behind every list a role can be
 * hidden from: the Radar and Top picks, the Pipeline and Compare.
 *
 * The screen changes at once and the write follows. Three rules hold on every
 * screen, and are here so no copy can lack one:
 *
 * - A write the server refused is said, and the role is drawn as it was. A row
 *   that returns without a word reads as a click that missed.
 * - A role that was hidden always leaves something to press: the toast's Undo,
 *   or the screen's own way back.
 * - An Undo that was refused leaves the same thing to press again.
 *
 * What differs stays with the screen: its writes, how it draws the role, and
 * its words. */
export interface HideableRole {
  /** The write that hides, and the one that brings back. Each may answer
   *  "superseded": a newer write for the role took its place, and speaks. */
  hide: () => Promise<unknown>;
  restore: () => Promise<unknown>;
  /** Draw the role as hidden or not: ahead of a write, and back if it is
   *  refused. Left out where the write draws for itself (`useRoleSaves`). */
  show?: (hidden: boolean) => void;
  /** A write landed: what it made stale on this screen. */
  landed?: (hidden: boolean) => void;
  /** A write was refused: read the screen again. The refusal may be an answer
   *  lost on the way back from a write that landed. */
  refused?: () => void;
  /** The way back once hidden: words for a toast with Undo, or a call that
   *  puts up the screen's own. Left out where the role's own control stays on
   *  screen. */
  back?: { text: string; undo: string } | (() => void);
  failed: { hide: string; restore: string };
}

export function useHideRole(key: string) {
  const { toast } = useToast();
  return useMemo(() => {
    const write = (role: HideableRole, hidden: boolean, done: () => void, failed: () => void) => {
      role.show?.(hidden);
      void (hidden ? role.hide() : role.restore()).then(
        (outcome) => {
          if (outcome === "superseded") return;
          role.landed?.(hidden);
          done();
        },
        () => {
          role.show?.(!hidden);
          failed();
          role.refused?.();
        },
      );
    };
    const undo = (role: HideableRole) =>
      role.back && typeof role.back !== "function" ? { label: role.back.undo, onClick: () => restore(role) } : undefined;

    const restore = (role: HideableRole) =>
      write(role, false, () => undefined, () => {
        if (typeof role.back === "function") role.back();
        toast({ key, tone: "error", text: role.failed.restore, action: undo(role) });
      });
    const hide = (role: HideableRole) =>
      write(
        role, true,
        () => {
          if (typeof role.back === "function") role.back();
          else if (role.back) toast({ key, text: role.back.text, action: undo(role) });
        },
        () => toast({ key, tone: "error", text: role.failed.hide }),
      );
    return { hide, restore };
  }, [key, toast]);
}
