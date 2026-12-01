import { useEffect, useRef, useState } from "react";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { api, isNotFound, type ApplicationCv } from "../../api";
import { date as formatDate } from "../../copy/format";
import {
  applicationsCvAdd,
  applicationsCvClose,
  applicationsCvDiscard,
  applicationsCvDiscardConfirm,
  applicationsCvDiscardLabel,
  applicationsCvDownload,
  applicationsCvDownloadFailed,
  applicationsCvDownloadLabel,
  applicationsCvDrop,
  applicationsCvEmpty,
  applicationsCvMarkSent,
  applicationsCvMarkSentUndo,
  applicationsCvNoPreview,
  applicationsCvOpen,
  applicationsCvReadFailed,
  applicationsCvReady,
  applicationsCvSent,
  applicationsCvSentWith,
  applicationsCvTitle,
  applicationsInterviewCancel,
} from "../../copy/gen/applications";
import { errorCvNotFound } from "../../copy/gen/errors";
import { Button, Dialog, FileDrop, FilePage, Icon, ResourceLoadState, useEscapeLayer, useToast } from "../../ui";
import { errorText } from "../../api/errorText";
import { recordDay } from "./recordDays";

/** The kinds of file a CV comes as, as the file chooser offers them. */
const CV_ACCEPT = ".pdf,.docx,.doc,.odt,.rtf,.txt,.md";

/** What the CV's state reads as beside its page and in the reader's head. */
function cvState(cv: ApplicationCv, now: Date): { state: string; when: string } {
  return cv.sent_at
    ? { state: applicationsCvSent({ day: recordDay(cv.sent_at, now) }), when: applicationsCvSentWith() }
    : { state: applicationsCvReady(), when: recordDay(cv.attached_at, now) };
}

/** Hands the file to the browser to save, under the name the person gave it. */
function saveFile(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  // After the click has handed the file over.
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

/** The file as the reader shows it: a PDF in the browser's own viewer, text
 *  as text, and any other kind as a word that it opens elsewhere. */
type Shown = { kind: "frame"; url: string } | { kind: "text"; text: string } | { kind: "none" };

/** The CV's bytes, read once the reader opens. A PDF is framed from an object
 *  URL, which is let go when the reader closes or a newer read replaces it. */
function useCvFile(jobId: number, cv: ApplicationCv) {
  const read = useAsyncResource(async (signal) => {
    const blob = await api.cvFile(jobId, cv.id, signal);
    let shown: Shown = { kind: "none" };
    if (cv.media_type === "application/pdf" && !signal.aborted) {
      shown = { kind: "frame", url: URL.createObjectURL(new Blob([blob], { type: "application/pdf" })) };
    } else if (cv.media_type.startsWith("text/")) {
      shown = { kind: "text", text: await blob.text() };
    }
    return { blob, shown };
  }, [jobId, cv.id, cv.media_type]);
  const file = read.data;
  useEffect(() => {
    const url = file?.shown.kind === "frame" ? file.shown.url : null;
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [file]);
  return { file, error: read.error, retry: read.retry };
}

/** The CV open to read, in the app's dialog: its state in the head with
 *  Mark as sent once the role is applied to, Download, the bin and Close; the
 *  file below. The bin asks first. */
function CvReader({ jobId, cv, applied, now, onClose, onMarkSent, onDiscard }: {
  jobId: number;
  cv: ApplicationCv;
  applied: boolean;
  now: Date;
  onClose: () => void;
  onMarkSent: (sent: boolean) => Promise<boolean>;
  onDiscard: () => void;
}) {
  const { file, error, retry } = useCvFile(jobId, cv);
  const [confirming, setConfirming] = useState(false);
  // What the person last said while the reader is open. Once pressed, Mark as
  // sent stays in its place as Undo, so a wrong press is taken back where it
  // was made, and the keyboard stays on it whenever the role's read lands.
  const [said, setSaid] = useState<boolean | null>(null);
  const marking = useRef(false);
  const mark = async () => {
    if (marking.current) return;
    marking.current = true;
    const sent = !said;
    try {
      if (await onMarkSent(sent)) setSaid(sent);
    } finally {
      marking.current = false;
    }
  };
  const bin = useRef<HTMLButtonElement>(null);
  const keep = () => {
    setConfirming(false);
    bin.current?.focus();
  };
  // While the question is open, Escape leaves just that.
  useEscapeLayer(confirming, keep);
  const { state, when } = cvState(cv, now);
  return (
    <Dialog isOpen onClose={onClose} label={cv.filename} width={720} surface="solid" className="app-overlay app-cv-reader">
      <div className="app-cv-reader-head">
        <p className="app-cv-reader-title">
          <span className="app-cv-state">{state}</span>
          <span className="app-cv-when">{when}</span>
        </p>
        {applied && (said !== null || !cv.sent_at) && (
          <Button variant="ghost" size="sm" onClick={() => void mark()}>
            <Icon name={said ? "undo" : "send"} size={16} />
            {said ? applicationsCvMarkSentUndo() : applicationsCvMarkSent()}
          </Button>
        )}
        <Button variant="ghost" size="sm" disabled={!file} onClick={() => file && saveFile(file.blob, cv.filename)}>
          <Icon name="download" size={16} />
          {applicationsCvDownload()}
        </Button>
        <Button ref={bin} variant="icon" size="sm" aria-label={applicationsCvDiscardLabel()} onClick={() => setConfirming(true)}>
          <Icon name="trash" size={16} />
        </Button>
        <span className="app-cv-reader-rule" aria-hidden="true" />
        <Button variant="icon" size="sm" aria-label={applicationsCvClose()} onClick={onClose}>
          <Icon name="close" size={16} />
        </Button>
      </div>
      {confirming && (
        <div className="app-comment-confirm app-cv-reader-confirm" role="group" aria-label={applicationsCvDiscardConfirm()}>
          <span>{applicationsCvDiscardConfirm()}</span>
          <Button variant="ghost" size="sm" onClick={keep}>{applicationsInterviewCancel()}</Button>
          <Button variant="danger" size="sm" onClick={onDiscard}>{applicationsCvDiscard()}</Button>
        </div>
      )}
      <div className="app-cv-reader-body" data-shown={file?.shown.kind}>
        {!file ? (
          <ResourceLoadState error={error} failed={applicationsCvReadFailed()} onRetry={retry} gone={isNotFound(error) ? errorCvNotFound() : undefined} />
        ) : file.shown.kind === "frame" ? (
          <iframe className="app-cv-reader-frame" title={cv.filename} src={`${file.shown.url}#toolbar=0&navpanes=0`} />
        ) : file.shown.kind === "text" ? (
          <pre className="app-cv-reader-text">{file.shown.text}</pre>
        ) : (
          <p className="app-cv-reader-note">{applicationsCvNoPreview()}</p>
        )}
      </div>
    </Dialog>
  );
}

/**
 * The CV kept with the role, under Pipeline in the side column: one page.
 * While the role is prepared or applied to, an empty page takes a CV the
 * person made, dropped on it or chosen; once one is kept, the page is marked
 * Ready to send, then Sent when the person's move applies to the role or they
 * mark it sent. Pressed, the page opens the CV to read, with Download and
 * Discard; pointed at, it offers Download in its corner.
 */
export function CvSection({ jobId, cv, preparing, applied, now, onAttach, onMarkSent, onDiscard }: {
  jobId: number;
  cv: ApplicationCv | null;
  /** The role is being prepared for an application: an empty page takes a CV. */
  preparing: boolean;
  /** The role is applied to: an empty page still takes a CV, and the reader
   *  marks one not sent as sent. */
  applied: boolean;
  now: Date;
  onAttach: (file: File) => Promise<boolean>;
  onMarkSent: (cv: ApplicationCv, sent: boolean) => Promise<boolean>;
  onDiscard: (cv: ApplicationCv) => Promise<boolean>;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  // An attach or a discard swaps the page for another element: the keyboard
  // moves to the one that replaces it, unless it is somewhere else by then.
  // While the computer's file chooser hands a file over, nothing holds it.
  const refocus = useRef(false);
  const cvId = cv?.id ?? null;
  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    // The person may have moved on while the file was on its way: the
    // keyboard follows the page only from nothing or from this section.
    const held = document.activeElement;
    if (held && held !== document.body && !box.current?.contains(held)) return;
    box.current?.querySelector<HTMLElement>(".ui-file-sheet")?.focus();
  }, [cvId]);
  if (!cv && !preparing && !applied) return null;

  const download = async (kept: ApplicationCv) => {
    try {
      saveFile(await api.cvFile(jobId, kept.id), kept.filename);
    } catch (caught) {
      toast({ key: "applications", tone: "error", text: errorText(caught, applicationsCvDownloadFailed()) });
    }
  };
  const attach = async (file: File) => {
    setBusy(true);
    const held = document.activeElement;
    refocus.current = !held || held === document.body || (box.current?.contains(held) ?? false);
    try {
      if (!(await onAttach(file))) refocus.current = false;
    } finally {
      setBusy(false);
    }
  };
  const { state, when } = cv ? cvState(cv, now) : { state: "", when: "" };

  return (
    <>
      <div className="section-title">{applicationsCvTitle()}</div>
      <div className="app-cv" ref={box}>
        {cv ? (
          <FilePage
            label={applicationsCvOpen()}
            onOpen={() => setReading(true)}
            mark={cv.sent_at ? "sent" : "ready"}
            corner={{ label: applicationsCvDownloadLabel(), onPress: () => void download(cv) }}
          />
        ) : (
          <FileDrop description={applicationsCvAdd()} dropText={applicationsCvDrop()} accept={CV_ACCEPT} busy={busy} onFile={(file) => void attach(file)}>
            {applicationsCvEmpty()}
          </FileDrop>
        )}
        {cv && (
          <p className="app-cv-text">
            <span className="app-cv-state">{state}</span>
            <time className="app-cv-when" dateTime={cv.sent_at ?? cv.attached_at} title={formatDate(cv.sent_at ?? cv.attached_at, "full")}>
              {when}
            </time>
          </p>
        )}
      </div>
      {cv && reading && (
        <CvReader
          jobId={jobId}
          cv={cv}
          applied={applied}
          now={now}
          onClose={() => setReading(false)}
          onMarkSent={(sent) => onMarkSent(cv, sent)}
          onDiscard={() => {
            setReading(false);
            refocus.current = true;
            void onDiscard(cv).then((gone) => {
              if (!gone) refocus.current = false;
            });
          }}
        />
      )}
    </>
  );
}
