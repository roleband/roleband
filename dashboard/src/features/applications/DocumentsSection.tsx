import { useEffect, useRef, useState } from "react";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import {
  api,
  isNotFound,
  type ApplicationDocument,
  type ApplicationDocuments,
  type ApplicationSubmission,
  type DocumentKind,
} from "../../api";
import { date as formatDate } from "../../copy/format";
import {
  applicationsCvAdd,
  applicationsCvAddFailed,
  applicationsCvClose,
  applicationsCvDiscard,
  applicationsCvDiscardConfirm,
  applicationsCvDiscardLabel,
  applicationsCvDownload,
  applicationsCvDownloadFailed,
  applicationsCvDownloadLabel,
  applicationsCvDrop,
  applicationsCvEmpty,
  applicationsDocumentsMarkSent,
  applicationsCvMarkSentUndo,
  applicationsCvName,
  applicationsCvNoPreview,
  applicationsCvOpen,
  applicationsCvReadFailed,
  applicationsCvReady,
  applicationsDocumentReplace,
  applicationsDocumentsHistoryLetter,
  applicationsDocumentsHistoryReady,
  applicationsDocumentsHistorySent,
  applicationsDocumentsHistoryTitle,
  applicationsDocumentsLastSent,
  applicationsDocumentsNewVersion,
  applicationsDocumentsSent,
  applicationsDocumentsTitle,
  applicationsInterviewCancel,
  applicationsLetterAdd,
  applicationsLetterAddFailed,
  applicationsLetterClose,
  applicationsLetterDiscardConfirm,
  applicationsLetterDiscardLabel,
  applicationsLetterDownloadFailed,
  applicationsLetterDownloadLabel,
  applicationsLetterEmpty,
  applicationsLetterName,
  applicationsLetterOpen,
  applicationsLetterReadFailed,
} from "../../copy/gen/applications";
import { errorDocumentNotFound } from "../../copy/gen/errors";
import { Button, Dialog, FileDrop, FilePage, Icon, Msg, ResourceLoadState, useEscapeLayer, useToast } from "../../ui";
import { errorText } from "../../api/errorText";
import { recordDay, recordMoment } from "./recordDays";
import { HistoryClock, type RecordLine } from "./RecordTimeline";

/** The kinds of file a CV or letter comes as, as the file chooser offers them. */
const DOCUMENT_ACCEPT = ".pdf,.docx,.doc,.odt,.rtf,.txt,.md";

/** The kinds in the order the section draws them: the CV, then the letter. */
const KINDS: readonly DocumentKind[] = ["cv", "letter"];

/** The words each kind is said with. Message functions, called at render. */
const WORDS: Record<DocumentKind, {
  name: () => string;
  add: () => string;
  empty: () => string;
  open: () => string;
  downloadLabel: () => string;
  downloadFailed: () => string;
  addFailed: () => string;
  discardLabel: () => string;
  discardConfirm: () => string;
  close: () => string;
  readFailed: () => string;
}> = {
  cv: {
    name: applicationsCvName,
    add: applicationsCvAdd,
    empty: applicationsCvEmpty,
    open: applicationsCvOpen,
    downloadLabel: applicationsCvDownloadLabel,
    downloadFailed: applicationsCvDownloadFailed,
    addFailed: applicationsCvAddFailed,
    discardLabel: applicationsCvDiscardLabel,
    discardConfirm: applicationsCvDiscardConfirm,
    close: applicationsCvClose,
    readFailed: applicationsCvReadFailed,
  },
  letter: {
    name: applicationsLetterName,
    add: applicationsLetterAdd,
    empty: applicationsLetterEmpty,
    open: applicationsLetterOpen,
    downloadLabel: applicationsLetterDownloadLabel,
    downloadFailed: applicationsLetterDownloadFailed,
    addFailed: applicationsLetterAddFailed,
    discardLabel: applicationsLetterDiscardLabel,
    discardConfirm: applicationsLetterDiscardConfirm,
    close: applicationsLetterClose,
    readFailed: applicationsLetterReadFailed,
  },
};

/** What a document's state reads as on its page's mark and in the reader's
 *  head: ready to send since the moment it was kept, or sent at the moment of
 *  its application. */
function documentState(doc: ApplicationDocument, sentAt: string | null, now: Date): { state: string; when: string } {
  return sentAt
    ? { state: applicationsDocumentsSent(), when: recordMoment(sentAt, now) }
    : { state: applicationsCvReady(), when: recordMoment(doc.attached_at, now) };
}

/** The role's documents as a history: each application sent, with the copies
 *  that went together, and each draft waiting to go, from the moment it was
 *  kept. A copy's name opens it. */
function documentLines(documents: ApplicationDocuments, open: (doc: ApplicationDocument) => void): RecordLine[] {
  const link = (doc: ApplicationDocument, words: string) => (
    <Button variant="link" size="sm" title={doc.filename} onClick={() => open(doc)}>{words}</Button>
  );
  const drafts = documents.drafts.map((doc): RecordLine => {
    const name = WORDS[doc.kind].name();
    return {
      key: `draft-${doc.id}`,
      at: doc.attached_at,
      text: <Msg of={applicationsDocumentsHistoryReady} elems={{ file: link(doc, name) }} />,
      words: applicationsDocumentsHistoryReady({ file: name }),
    };
  });
  const sends = documents.submissions.map((submission): RecordLine => {
    const cv = submission.documents.find((d) => d.kind === "cv");
    const letter = submission.documents.find((d) => d.kind === "letter");
    const held: Held = cv && letter ? "both" : letter ? "letter" : "cv";
    const names = { cv: applicationsCvName(), letter: applicationsDocumentsHistoryLetter() };
    return {
      key: `sent-${submission.id}`,
      at: submission.sent_at,
      text: (
        <Msg
          of={applicationsDocumentsHistorySent}
          args={{ held }}
          elems={{ cv: cv ? link(cv, names.cv) : null, letter: letter ? link(letter, names.letter) : null }}
        />
      ),
      words: applicationsDocumentsHistorySent({ held, ...names }),
    };
  });
  return [...drafts, ...sends];
}

/** Hands the file to the browser to save, under the name the person gave it. */
/** Which drafts a send takes: every one the role holds. */
type Held = "cv" | "letter" | "both";

function heldOf(drafts: readonly ApplicationDocument[]): Held {
  const kinds = new Set(drafts.map((d) => d.kind));
  if (kinds.has("cv") && kinds.has("letter")) return "both";
  return kinds.has("letter") ? "letter" : "cv";
}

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

/** The document's bytes, read once the reader opens. A PDF is framed from an
 *  object URL, which is let go when the reader closes or a newer read replaces it. */
function useDocumentFile(jobId: number, doc: ApplicationDocument) {
  const read = useAsyncResource(async (signal) => {
    const blob = await api.documentFile(jobId, doc.id, signal);
    let shown: Shown = { kind: "none" };
    if (doc.media_type === "application/pdf" && !signal.aborted) {
      shown = { kind: "frame", url: URL.createObjectURL(new Blob([blob], { type: "application/pdf" })) };
    } else if (doc.media_type.startsWith("text/")) {
      shown = { kind: "text", text: await blob.text() };
    }
    return { blob, shown };
  }, [jobId, doc.id, doc.media_type]);
  const file = read.data;
  useEffect(() => {
    const url = file?.shown.kind === "frame" ? file.shown.url : null;
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [file]);
  return { file, error: read.error, retry: read.retry };
}

/** A CV or letter open to read, in the app's dialog: its state in the head;
 *  for a draft, Mark as sent once the role is applied to, Replace and the
 *  bin; Download and Close for every one; the file below. A copy that was
 *  sent is read only. The bin asks first. */
function DocumentReader({ jobId, doc, sentAt, applied, pending, settling, held, now, onClose, onMarkSent, onUndoSent, onReplace, onDiscard }: {
  jobId: number;
  doc: ApplicationDocument;
  /** The day the application it went with was sent; null for a draft. */
  sentAt: string | null;
  applied: boolean;
  /** A file of this kind is on its way: until it is kept, the draft shown is
   *  not the one a send or another replacement would name. */
  pending: boolean;
  /** A file of either kind is on its way. A send takes every draft the role
   *  holds, so Mark as sent and Undo wait for both kinds. */
  settling: boolean;
  /** The drafts Mark as sent records as gone: the role's, together. */
  held: Held;
  now: Date;
  onClose: () => void;
  onMarkSent: () => Promise<boolean>;
  onUndoSent: () => Promise<boolean>;
  onReplace: (file: File) => void;
  onDiscard: () => void;
}) {
  const { file, error, retry } = useDocumentFile(jobId, doc);
  const words = WORDS[doc.kind];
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
      if (await (sent ? onMarkSent() : onUndoSent())) setSaid(sent);
    } finally {
      marking.current = false;
    }
  };
  const chooser = useRef<HTMLInputElement>(null);
  const bin = useRef<HTMLButtonElement>(null);
  const keep = () => {
    setConfirming(false);
    bin.current?.focus();
  };
  const { state, when } = documentState(doc, sentAt, now);
  const draft = sentAt === null;
  // The question is about a draft: once the copy is sent it no longer stands.
  const asking = confirming && draft && !said;
  // While the question is open, Escape leaves just that.
  useEscapeLayer(asking, keep);
  return (
    <Dialog isOpen onClose={onClose} label={doc.filename} width={720} surface="solid" className="app-overlay app-cv-reader">
      <div className="app-cv-reader-head">
        <p className="app-cv-reader-title">
          <span className="app-cv-state">{state}</span>
          <span className="app-cv-when">{when}</span>
        </p>
        {applied && (said !== null || draft) && (
          <Button variant="ghost" size="sm" disabled={settling} onClick={() => void mark()}>
            <Icon name={said ? "undo" : "send"} size={16} />
            {said ? applicationsCvMarkSentUndo() : applicationsDocumentsMarkSent({ held })}
          </Button>
        )}
        {draft && !said && (
          <>
            <Button variant="ghost" size="sm" disabled={pending} onClick={() => chooser.current?.click()}>
              <Icon name="upload" size={16} />
              {applicationsDocumentReplace()}
            </Button>
            <input
              ref={chooser}
              type="file"
              hidden
              accept={DOCUMENT_ACCEPT}
              onChange={(event) => {
                const chosen = event.currentTarget.files?.[0];
                event.currentTarget.value = "";
                if (chosen && !pending) onReplace(chosen);
              }}
            />
          </>
        )}
        <Button variant="ghost" size="sm" disabled={!file} onClick={() => file && saveFile(file.blob, doc.filename)}>
          <Icon name="download" size={16} />
          {applicationsCvDownload()}
        </Button>
        {draft && !said && (
          <Button ref={bin} variant="icon" size="sm" disabled={pending} aria-label={words.discardLabel()} onClick={() => setConfirming(true)}>
            <Icon name="trash" size={16} />
          </Button>
        )}
        <span className="app-cv-reader-rule" aria-hidden="true" />
        <Button variant="icon" size="sm" aria-label={words.close()} onClick={onClose}>
          <Icon name="close" size={16} />
        </Button>
      </div>
      {asking && (
        <div className="app-comment-confirm app-cv-reader-confirm" role="group" aria-label={words.discardConfirm()}>
          <span>{words.discardConfirm()}</span>
          <Button variant="ghost" size="sm" onClick={keep}>{applicationsInterviewCancel()}</Button>
          <Button variant="danger" size="sm" onClick={onDiscard}>{applicationsCvDiscard()}</Button>
        </div>
      )}
      <div className="app-cv-reader-body" data-shown={file?.shown.kind}>
        {!file ? (
          <ResourceLoadState error={error} failed={words.readFailed()} onRetry={retry} gone={isNotFound(error) ? errorDocumentNotFound() : undefined} />
        ) : file.shown.kind === "frame" ? (
          <iframe className="app-cv-reader-frame" title={doc.filename} src={`${file.shown.url}#toolbar=0&navpanes=0`} />
        ) : file.shown.kind === "text" ? (
          <pre className="app-cv-reader-text">{file.shown.text}</pre>
        ) : (
          <p className="app-cv-reader-note">{applicationsCvNoPreview()}</p>
        )}
      </div>
    </Dialog>
  );
}

/** Where a document stands in the role's documents: its row, and the
 *  application it went with, or none for a draft. */
type Placed = { doc: ApplicationDocument; submission: ApplicationSubmission | null };

function place(documents: ApplicationDocuments, id: number): Placed | null {
  const draft = documents.drafts.find((d) => d.id === id);
  if (draft) return { doc: draft, submission: null };
  for (const submission of documents.submissions) {
    const doc = submission.documents.find((d) => d.id === id);
    if (doc) return { doc, submission };
  }
  return null;
}

/** The document the reader shows: the one opened, wherever it now stands; a
 *  draft put aside by its replacement gives way to the draft of its kind. */
function shownIn(documents: ApplicationDocuments, reading: { id: number; kind: DocumentKind } | null): Placed | null {
  if (!reading) return null;
  const found = place(documents, reading.id);
  if (found) return found;
  const draft = documents.drafts.find((d) => d.kind === reading.kind);
  return draft ? { doc: draft, submission: null } : null;
}

/**
 * The CV and cover letter kept with the role, under Pipeline in the side
 * column. While the role is prepared or applied to, two pages side by side
 * hold the drafts to send next: an empty one takes a file the person made,
 * dropped on it or chosen. Once the role's application is sent, by the
 * person's move that applies or Mark as sent, the pages show the copies that
 * went, and New version brings the empty pages back. Under each page is its
 * name alone: its mark says whether it waits or went. Once anything was
 * sent, a row says when, as Sent for the copies on the pages or Last sent
 * for drafts that followed them, and its clock opens every send and draft,
 * the newest first. A page opens its file to read; pointed at, it offers
 * Download in its corner.
 */
export function DocumentsSection({ jobId, documents, preparing, applied, now, column, onKeep, onSend, onTakeBack, onDiscard }: {
  jobId: number;
  documents: ApplicationDocuments;
  /** The role is being prepared for an application: the empty pages take files. */
  preparing: boolean;
  /** The role is applied to: the empty pages still take files, and the
   *  reader marks the drafts sent. */
  applied: boolean;
  now: Date;
  /** The side column the history opens across. */
  column: HTMLElement | null;
  /** Keeps a file as the role's draft of its kind, in place of `replaces`. */
  onKeep: (kind: DocumentKind, file: File, replaces: ApplicationDocument | null) => Promise<boolean>;
  onSend: () => Promise<boolean>;
  onTakeBack: (submission: ApplicationSubmission) => Promise<boolean>;
  onDiscard: (doc: ApplicationDocument) => Promise<boolean>;
}) {
  const { toast } = useToast();
  const { drafts, submissions } = documents;
  // The kinds whose file is on its way: a CV and a letter can be sent at once.
  const [busy, setBusy] = useState<ReadonlySet<DocumentKind>>(() => new Set());
  const [adding, setAdding] = useState(false);
  const [reading, setReading] = useState<{ id: number; kind: DocumentKind } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const latest = submissions[0] ?? null;
  // A send while new versions were being added ends the adding: the pages
  // show what went.
  const latestId = latest?.id ?? null;
  const [seenLatest, setSeenLatest] = useState(latestId);
  if (latestId !== seenLatest) {
    setSeenLatest(latestId);
    setAdding(false);
  }
  // A keep or a discard swaps a page for another element: the keyboard moves
  // to the one in its place, unless it is somewhere else by then. While the
  // computer's file chooser hands a file over, nothing holds it. Each kind's
  // request waits for its own page to change, so a CV landing first leaves a
  // letter's request for the letter's page.
  const refocus = useRef(new Map<DocumentKind, string>());
  const pageOf = (kind: DocumentKind) => `${drafts.find((d) => d.kind === kind)?.id ?? "-"}:${adding}`;
  const awaitPage = (kind: DocumentKind) => refocus.current.set(kind, pageOf(kind));
  const focusPage = (kind: DocumentKind) => {
    // The person may have moved on while the file was on its way: the
    // keyboard follows the page only from nothing or from this section.
    const held = document.activeElement;
    if (held && held !== document.body && !box.current?.contains(held)) return;
    box.current?.querySelector<HTMLElement>(`[data-kind="${kind}"] .ui-file-sheet`)?.focus();
  };
  useEffect(() => {
    for (const [kind, before] of refocus.current) {
      if (pageOf(kind) === before) continue;
      refocus.current.delete(kind);
      focusPage(kind);
    }
  });
  // The document a reader was opened on, and the kind whose page takes the
  // keyboard back when a reader that followed a replacement closes.
  const opening = useRef<number | null>(null);
  const returnTo = useRef<DocumentKind | null>(null);
  const open = (doc: ApplicationDocument) => {
    opening.current = doc.id;
    setReading({ id: doc.id, kind: doc.kind });
  };
  useEffect(() => {
    const kind = returnTo.current;
    if (reading || !kind) return;
    returnTo.current = null;
    // Only where the dialog could hand the keyboard back to nothing.
    if (document.activeElement && document.activeElement !== document.body) return;
    box.current?.querySelector<HTMLElement>(`[data-kind="${kind}"] .ui-file-sheet`)?.focus();
  }, [reading]);

  const opened = shownIn(documents, reading);
  // A reader that followed a replacement holds on to it by its own id, so it
  // stays open on that copy once it is sent and no draft of its kind is left.
  const openedId = opened?.doc.id;
  useEffect(() => {
    if (openedId !== undefined && reading && openedId !== reading.id) setReading({ id: openedId, kind: reading.kind });
  }, [openedId, reading]);

  const showDrafts = drafts.length > 0 || adding || (!latest && (preparing || applied));
  if (!showDrafts && !latest) return null;

  const download = async (doc: ApplicationDocument) => {
    try {
      saveFile(await api.documentFile(jobId, doc.id), doc.filename);
    } catch (caught) {
      toast({ key: "applications", tone: "error", text: errorText(caught, WORDS[doc.kind].downloadFailed()) });
    }
  };
  const keep = async (kind: DocumentKind, file: File, replaces: ApplicationDocument | null) => {
    setBusy((pending) => new Set(pending).add(kind));
    const held = document.activeElement;
    const follow = !held || held === document.body || (box.current?.contains(held) ?? false);
    if (follow) awaitPage(kind);
    else refocus.current.delete(kind);
    try {
      if (!(await onKeep(kind, file, replaces))) refocus.current.delete(kind);
    } finally {
      setBusy((pending) => {
        const left = new Set(pending);
        left.delete(kind);
        return left;
      });
    }
  };
  const page = (doc: ApplicationDocument, sentAt: string | null) => (
    <div className="app-docs-slot" data-kind={doc.kind} key={doc.id}>
      <FilePage
        label={WORDS[doc.kind].open()}
        note={documentState(doc, sentAt, now).state}
        onOpen={() => open(doc)}
        mark={sentAt ? "sent" : "ready"}
        corner={{ label: WORDS[doc.kind].downloadLabel(), onPress: () => void download(doc) }}
      />
      <p className="app-cv-text">
        <span className="app-cv-state">{WORDS[doc.kind].name()}</span>
      </p>
    </div>
  );

  return (
    <>
      <div className="section-title">{applicationsDocumentsTitle()}</div>
      <div className="app-docs" ref={box}>
        <div className="app-docs-pages">
          {showDrafts
            ? KINDS.map((kind) => {
              const draft = drafts.find((d) => d.kind === kind);
              return draft ? page(draft, null) : (
                <div className="app-docs-slot" data-kind={kind} key={kind}>
                  <FileDrop
                    description={WORDS[kind].add()}
                    dropText={applicationsCvDrop()}
                    accept={DOCUMENT_ACCEPT}
                    busy={busy.has(kind)}
                    onFile={(file) => void keep(kind, file, null)}
                  >
                    {WORDS[kind].empty()}
                  </FileDrop>
                  <p className="app-cv-text">
                    <span className="app-cv-state">{WORDS[kind].name()}</span>
                  </p>
                </div>
              );
            })
            : latest!.documents.map((doc) => page(doc, latest!.sent_at))}
        </div>
        {latest && (
          <dl className="kv app-docs-facts">
            <dt>{showDrafts ? applicationsDocumentsLastSent() : applicationsDocumentsSent()}</dt>
            <dd className="jd-listed">
              <time dateTime={latest.sent_at} title={formatDate(latest.sent_at, "full")}>{recordDay(latest.sent_at, now)}</time>
              <HistoryClock
                title={applicationsDocumentsHistoryTitle()}
                column={column}
                now={now}
                lines={(close) => documentLines(documents, (doc) => {
                  close();
                  open(doc);
                })}
              />
            </dd>
          </dl>
        )}
        {!showDrafts && (preparing || applied) && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              awaitPage("cv");
              setAdding(true);
            }}
          >
            <Icon name="plus" size={16} />
            {applicationsDocumentsNewVersion()}
          </Button>
        )}
      </div>
      {opened && (
        <DocumentReader
          key={opened.doc.id}
          jobId={jobId}
          doc={opened.doc}
          sentAt={opened.submission?.sent_at ?? null}
          applied={applied}
          pending={busy.has(opened.doc.kind)}
          settling={busy.size > 0}
          held={heldOf(documents.drafts)}
          now={now}
          onClose={() => {
            // A reader that followed a replacement was opened from a page
            // that is gone: the keyboard goes back to the page in its place.
            if (opened.doc.id !== opening.current) returnTo.current = opened.doc.kind;
            setReading(null);
          }}
          onMarkSent={onSend}
          onUndoSent={async () => {
            const sent = place(documents, opened.doc.id)?.submission;
            return sent ? onTakeBack(sent) : false;
          }}
          onReplace={(file) => void keep(opened.doc.kind, file, opened.doc)}
          onDiscard={() => {
            const gone = opened.doc;
            setReading(null);
            awaitPage(gone.kind);
            void onDiscard(gone).then((done) => {
              if (!done) refocus.current.delete(gone.kind);
            });
          }}
        />
      )}
    </>
  );
}
