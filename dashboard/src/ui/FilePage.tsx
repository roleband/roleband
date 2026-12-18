import { useEffect, useId, useRef, useState, type DragEvent, type ReactNode } from "react";
import { Icon } from "./Icon";
import "./FilePage.css";

/* A file the person keeps, drawn as a small page: a name, a line of contact,
   then sections, in strokes of the ink. The drawing is the same for every
   file; what is written on it is the person's, and is read in full where the
   page opens. */

/** The strokes of the page: a name, a contact line, then three sections of
 *  text. Widths are fractions of the page's text column. */
const STROKES: readonly (readonly [kind: "name" | "contact" | "head" | "text", width: number])[] = [
  ["name", 56], ["contact", 44],
  ["head", 30], ["text", 100], ["text", 94], ["text", 72],
  ["head", 30], ["text", 100], ["text", 88], ["text", 96], ["text", 60],
  ["head", 30], ["text", 92], ["text", 54],
];

export interface FilePageProps {
  /** What a press does, for the screen reader: "Open the CV". */
  label: string;
  /** The words of the mark, shown on hover and said after the label: "Ready to send". */
  note?: string;
  onOpen: () => void;
  /** The state marked in the page's corner: ready to use, or sent. */
  mark?: "ready" | "sent";
  /** The corner button shown while the page is pointed at or holds the
   *  keyboard, beside the page's own press: a download. */
  corner?: { label: string; onPress: () => void };
}

/** A file as a page. The page is one button, which opens the file; the
 *  corner's button is its sibling, so neither press holds the other. */
export function FilePage({ label, note, onOpen, mark, corner }: FilePageProps) {
  return (
    <div className="ui-file-page">
      <button type="button" className="ui-file-sheet" aria-label={label} title={note} onClick={onOpen}>
        <span className="ui-file-strokes" aria-hidden="true">
          {STROKES.map(([kind, width], index) => (
            <i key={index} data-kind={kind} style={{ width: `${width}%` }} />
          ))}
        </span>
        {mark && (
          <span className="ui-file-mark" data-mark={mark} aria-hidden="true">
            <Icon name={mark === "ready" ? "check" : "send"} size={mark === "ready" ? 14 : 12} />
          </span>
        )}
      </button>
      {corner && (
        <button type="button" className="ui-file-corner" aria-label={corner.label} title={corner.label} onClick={corner.onPress}>
          <Icon name="download" size={14} />
        </button>
      )}
    </div>
  );
}

export interface FileDropProps {
  /** What a press does, for the screen reader: "Add a CV you made". It is
   *  said after the page's own words, which name the page: a name that holds
   *  the words on screen is the one a person reading them, or saying them to
   *  speech control, finds. */
  description: string;
  /** The words on the empty page, and its name. */
  children: ReactNode;
  /** The words while a file is held over it. */
  dropText: ReactNode;
  /** The file kinds the chooser offers, as `<input accept>` takes them. */
  accept: string;
  onFile: (file: File) => void;
  /** A file is on its way: the page takes no other. */
  busy?: boolean;
}

/** An empty page that takes one file: pressed, it opens the computer's file
 *  chooser; a file dropped on it is taken as chosen. While a file is on its
 *  way the page keeps the keyboard and takes no other. While it is shown, a
 *  file let go beside it is refused rather than opened in the window in
 *  place of the app; a field that takes dropped text keeps its own drop. */
export function FileDrop({ description, children, dropText, accept, onFile, busy = false }: FileDropProps) {
  const input = useRef<HTMLInputElement>(null);
  const described = useId();
  useEffect(() => {
    const stray = (event: globalThis.DragEvent) => {
      if (event.defaultPrevented || !event.dataTransfer?.types.includes("Files")) return;
      const at = event.target instanceof Element ? event.target : null;
      if (at?.closest("input, textarea, [contenteditable]:not([contenteditable='false'])")) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "none";
    };
    window.addEventListener("dragover", stray);
    window.addEventListener("drop", stray);
    return () => {
      window.removeEventListener("dragover", stray);
      window.removeEventListener("drop", stray);
    };
  }, []);
  // Counted, not flagged: dragging across the page's own words enters and
  // leaves them, and the page is held over until the last of those is left.
  const [over, setOver] = useState(0);
  const holdsFiles = (event: DragEvent) => event.dataTransfer.types.includes("Files");
  const take = (files: FileList | null) => {
    const file = files?.[0];
    if (file && !busy) onFile(file);
  };
  return (
    <div className="ui-file-page">
      <button
        type="button"
        className="ui-file-sheet ui-file-empty"
        aria-describedby={described}
        aria-busy={busy || undefined}
        aria-disabled={busy || undefined}
        data-over={over > 0 ? "" : undefined}
        onClick={() => {
          if (!busy) input.current?.click();
        }}
        onDragEnter={(event) => {
          if (!holdsFiles(event) || busy) return;
          event.preventDefault();
          setOver((n) => n + 1);
        }}
        onDragOver={(event) => {
          if (!holdsFiles(event) || busy) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
        }}
        onDragLeave={() => setOver((n) => Math.max(0, n - 1))}
        onDrop={(event) => {
          event.preventDefault();
          setOver(0);
          take(event.dataTransfer.files);
        }}
      >
        <Icon name="upload" size={18} />
        <span>{over > 0 ? dropText : children}</span>
      </button>
      <span id={described} hidden>
        {description}
      </span>
      <input
        ref={input}
        className="ui-file-input"
        type="file"
        accept={accept}
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          take(event.currentTarget.files);
          // The same file chosen again after a refusal is a new choice.
          event.currentTarget.value = "";
        }}
      />
    </div>
  );
}
