/**
 * How a window holding a draft closes: Cancel and Escape close it, a press
 * outside closes it only while nothing is typed in it, and nothing closes it
 * while its save is on its way. That write is the draft's only copy until it
 * lands, and a failure is said beside what was typed. What counts as a
 * change is each window's own (`changed`).
 */
export function draftGuard({ changed, saving, onClose }: {
  changed: boolean;
  saving: boolean;
  onClose: () => void;
}): { dismiss: () => void; closeOnScrim: boolean } {
  return {
    dismiss: () => {
      if (!saving) onClose();
    },
    closeOnScrim: !changed && !saving,
  };
}
