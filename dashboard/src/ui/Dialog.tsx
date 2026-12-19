import { ReactNode } from "react";
import { Overlay } from "./Overlay";
import "./Dialog.css";

// Modal, centered overlay shell: dim scrim, focus trap, Escape/scrim close.

/** The standard's three widths (docs/ui.md, "Windows"): a question, a form or
 *  a list to choose from, a reader or a table. */
export type DialogSize = "small" | "medium" | "large";

export interface DialogProps {
  isOpen: boolean;
  onClose: () => void;
  children: ReactNode;
  label: string;
  /** A window on the standard: one of its widths, drawn as a head, a body
   *  that alone scrolls and a pinned foot (`DialogHead`, `DialogBody`,
   *  `DialogFoot`), with its top edge held where it opened, so a second step
   *  in the same frame never moves it. */
  size?: DialogSize;
  /** Content width, for a window not yet on the standard; the dialog never
   *  exceeds the viewport. Ignored with `size`. */
  width?: number | string;
  surface?: "glass" | "solid";
  className?: string;
  /** Set false for confirm-style dialogs that must be answered. Default true. */
  closeOnScrim?: boolean;
}

/** Each width's class, written whole so a sheet's rule can be traced to it. */
const SIZE_CLASS: Record<DialogSize, string> = {
  small: "ui-dialog-small",
  medium: "ui-dialog-medium",
  large: "ui-dialog-large",
};

export function Dialog({
  isOpen,
  onClose,
  children,
  label,
  size,
  width,
  surface = "glass",
  className,
  closeOnScrim = true,
}: DialogProps) {
  const classes = [
    "ui-dialog",
    size && `ui-dialog-standard ${SIZE_CLASS[size]}`,
    surface === "solid" && "ui-dialog-solid",
    className,
  ].filter(Boolean).join(" ");
  return (
    <Overlay
      isOpen={isOpen}
      onClose={onClose}
      label={label}
      modal
      scrim
      closeOnScrim={closeOnScrim}
      wrapperClassName={`ui-dialog-wrap${size ? " ui-dialog-wrap-standard" : ""}`}
      className={classes}
      style={!size && width != null ? { width } : undefined}
    >
      {children}
    </Overlay>
  );
}

/** The window's head: its title, and the thing it is about. It never scrolls. */
export function DialogHead({ children, className }: { children: ReactNode; className?: string }) {
  return <header className={`ui-dialog-head${className ? ` ${className}` : ""}`}>{children}</header>;
}

/** The window's body: the one part that scrolls. */
export function DialogBody({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={`ui-dialog-body${className ? ` ${className}` : ""}`}>{children}</div>;
}

/** The window's foot: its actions, pinned under the body. A destructive
 *  action stands apart at the start as `.is-leading`. */
export function DialogFoot({ children, className }: { children: ReactNode; className?: string }) {
  return <footer className={`ui-dialog-foot${className ? ` ${className}` : ""}`}>{children}</footer>;
}
