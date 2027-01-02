import { ReactNode, useLayoutEffect, useRef, useState } from "react";
import { Overlay } from "./Overlay";
import { useWholePixels } from "./wholePixels";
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
  // The browser works out where the window stands, which is rarely on whole
  // pixels; the page behind it is, and only what stands on them is drawn sharp.
  const content = useRef<HTMLDivElement | null>(null);
  useWholePixels(content, isOpen);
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
      contentRef={content}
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

const FOCUSABLE = /* not copy */ 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** The window's body: the one part that scrolls. While it scrolls and holds
 *  nothing the keyboard can reach, it is a Tab stop itself, so the arrows
 *  and Page keys can scroll it; with a control inside, Tab reaches that and
 *  the body stays out of the order. */
export function DialogBody({ children, className }: { children: ReactNode; className?: string }) {
  const body = useRef<HTMLDivElement>(null);
  const [reach, setReach] = useState(false);
  useLayoutEffect(() => {
    const at = body.current;
    if (!at) return;
    const measure = () => setReach(at.scrollHeight > at.clientHeight && at.querySelector(FOCUSABLE) == null);
    measure();
    const resized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    resized?.observe(at);
    const changed = new MutationObserver(measure);
    changed.observe(at, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled", "tabindex", "href"] });
    return () => {
      resized?.disconnect();
      changed.disconnect();
    };
  }, []);
  return (
    <div ref={body} className={`ui-dialog-body${className ? ` ${className}` : ""}`} tabIndex={reach ? 0 : undefined}>
      {children}
    </div>
  );
}

/** The window's foot: its actions, pinned under the body. A destructive
 *  action stands apart at the start as `.is-leading`. */
export function DialogFoot({ children, className }: { children: ReactNode; className?: string }) {
  return <footer className={`ui-dialog-foot${className ? ` ${className}` : ""}`}>{children}</footer>;
}
