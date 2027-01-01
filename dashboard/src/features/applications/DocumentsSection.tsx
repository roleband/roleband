import { Fragment, useEffect, useRef, useState } from "react";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { currentCv, putAside, sentCv } from "./cvStep";
import {
  api,
  isNotFound,
  type ApplicationCard,
  type ApplicationDocument,
  type ApplicationDocuments,
  type ApplicationSubmission,
  type DocumentKind,
} from "../../api";
import { date as formatDate } from "../../copy/format";
import {
  applicationsCvAdd,
  applicationsCvAskChanges,
  applicationsCvChangesSay,
  applicationsCvChangesSentence,
  applicationsCvAddFailed,
  applicationsCvClose,
  applicationsCvDiscard,
  applicationsCvDiscardConfirm,
  applicationsCvDiscardLabel,
  applicationsCvDownload,
  applicationsCvDraft,
  applicationsCvDraftOpen,
  applicationsCvDraftWaits,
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
  applicationsCvUse,
  applicationsCvUseFailed,
  applicationsCvUseConfirm,
  applicationsDocumentReplace,
  applicationsDocumentsHistoryLetter,
  applicationsDocumentsHistoryReady,
  applicationsDocumentsHistoryReview,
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
  applicationsPostingThen,
  applicationsPostingThenNone,
  applicationsPostingThenNoText,
  applicationsPostingThenReadFailed,
  applicationsPostingThenSay,
} from "../../copy/gen/applications";
import { errorDocumentNotFound } from "../../copy/gen/errors";
import { Button, Content, Dialog, FileDrop, FilePage, Icon, Msg, ResourceLoadState, useEscapeLayer, useToast } from "../../ui";
import { errorText } from "../../api/errorText";
import { companyName } from "../../format";
import { PostingText } from "../../patterns/jobs/PostingText";
import { HandOff, inSentence, useAssistants } from "../../patterns/assistantInvite/HandOff";
import { recordDay, recordMoment } from "./recordDays";
import { HistoryClock, type RecordLine } from "./RecordTimeline";
import { saveFile } from "./saveFile";
import type { Chosen } from "./usePostingWorkspace";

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
function documentState(doc: ApplicationDocument, sentAt: string | null, waiting: boolean, now: Date): { state: string; when: string } {
  if (waiting) return { state: applicationsCvDraft(), when: recordMoment(doc.attached_at, now) };
  return sentAt
    ? { state: applicationsDocumentsSent(), when: recordMoment(sentAt, now) }
    : { state: applicationsCvReady(), when: recordMoment(doc.attached_at, now) };
}

/** The role's documents as a history: each application sent, with the copies
 *  that went together, and each draft waiting to go or to be read, from the
 *  moment it was kept. A copy's name opens it. */
function documentLines(documents: ApplicationDocuments, open: (doc: ApplicationDocument) => void): RecordLine[] {
  const link = (doc: ApplicationDocument, words: string) => (
    <Button variant="link" size="sm" title={doc.filename} onClick={() => open(doc)}>{words}</Button>
  );
  const names = { cv: applicationsCvName(), letter: applicationsDocumentsHistoryLetter() };
  const drafts = documents.drafts.map((doc): RecordLine => {
    const name = names[doc.kind];
    return {
      key: `draft-${doc.id}`,
      at: doc.attached_at,
      text: <Msg of={applicationsDocumentsHistoryReady} elems={{ file: link(doc, name) }} />,
      words: applicationsDocumentsHistoryReady({ file: name }),
    };
  });
  const waiting = documents.for_review.map((doc): RecordLine => {
    const name = names[doc.kind];
    return {
      key: `review-${doc.id}`,
      at: doc.attached_at,
      text: <Msg of={applicationsDocumentsHistoryReview} elems={{ file: link(doc, name) }} />,
      words: applicationsDocumentsHistoryReview({ file: name }),
    };
  });
  const sends = documents.submissions.map((submission): RecordLine => {
    const cv = submission.documents.find((d) => d.kind === "cv");
    const letter = submission.documents.find((d) => d.kind === "letter");
    const held: Held = cv && letter ? "both" : letter ? "letter" : "cv";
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
  return [...waiting, ...drafts, ...sends];
}

/** Which drafts a send takes: every one the role holds. */
type Held = "cv" | "letter" | "both";

function heldOf(drafts: readonly ApplicationDocument[]): Held {
  const kinds = new Set(drafts.map((d) => d.kind));
  if (kinds.has("cv") && kinds.has("letter")) return "both";
  return kinds.has("letter") ? "letter" : "cv";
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

/** The posting one send kept, read while that send is given; a send that kept
 *  none has nothing to read. */
function useSentPosting(jobId: number, submission: ApplicationSubmission | null) {
  const id = submission && submission.posting !== "not_kept" ? submission.id : null;
  return useAsyncResource(async (signal) => (id === null ? null : api.sentPosting(jobId, id, signal)), [jobId, id]);
}

/** The posting as it read on the day the application was recorded as sent,
 *  which the employer may have changed since. A send that kept none, or knew
 *  the title alone, says that: the posting's words now may be others. */
function SentPosting({ submission, day, read }: {
  submission: ApplicationSubmission;
  /** The day of the send, as the page writes days. */
  day: string;
  read: ReturnType<typeof useSentPosting>;
}) {
  const { data, error, retry } = read;
  if (submission.posting === "not_kept") return <p className="app-cv-reader-note">{applicationsPostingThenNone()}</p>;
  if (!data) return <ResourceLoadState error={error} failed={applicationsPostingThenReadFailed()} onRetry={retry} />;
  return (
    // Focusable, so the keyboard can scroll it.
    <article className="app-cv-reader-posting" tabIndex={0} aria-label={applicationsPostingThenSay({ day })}>
      <h1><Content text={data.title ?? ""} /></h1>
      {data.kept === "no_text"
        ? <p className="jd-empty">{applicationsPostingThenNoText({ day })}</p>
        : <PostingText sections={data.description_sections} fallback={data.description_text} />}
    </article>
  );
}

/** The role a document is for, as the sentence to the assistant names it. */
export type DocumentRole = Pick<ApplicationCard, "title" | "company">;

/** The question before a choice deletes the CV chosen earlier, by its name.
 *  `since`: it was chosen after the person was last asked. */
const displaceWords = ({ about, since }: { about: ApplicationDocument; since: boolean }) =>
  applicationsCvUseConfirm({ file: about.filename, since: since ? "yes" : "no" });

/** A CV or letter open to read, in the app's dialog: its state in the head;
 *  for a draft to send, Mark as sent once the role is applied to, Replace and
 *  the bin; Download and Close for every one; the file below. A CV the
 *  person's assistant made that waits for them offers Use this CV and Ask for
 *  changes in place of those. A copy that was sent is read only, and turns to
 *  the posting as it read on the day of the send and back. The bin asks first,
 *  and so does a choice that deletes the CV chosen before. */
function DocumentReader({ jobId, role, doc, submission, waiting, displaces, applied, pending, settling, held, now, onClose, onChoose, onUnchoose, onMarkSent, onUndoSent, onReplace, onDiscard }: {
  jobId: number;
  role: DocumentRole;
  doc: ApplicationDocument;
  /** The person has not chosen it yet: their assistant put it here. */
  waiting: boolean;
  /** The CV the person chose before, whose place choosing this one takes. */
  displaces: ApplicationDocument | null;
  /** `replaces` is the CV the person was asked about, null when none was. */
  onChoose: (replaces: number | null) => Promise<Chosen>;
  onUnchoose: () => Promise<boolean>;
  /** The application it went with; null for a draft. */
  submission: ApplicationSubmission | null;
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
  const sentAt = submission?.sent_at ?? null;
  // Only a send has a posting to turn to: taken back, the file shows again.
  const [turned, setTurned] = useState(false);
  const posting = turned ? submission : null;
  if (turned && !submission) setTurned(false);
  const sentPosting = useSentPosting(jobId, posting);
  const sentDay = sentAt === null ? "" : recordDay(sentAt, now);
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
  const use = useRef<HTMLButtonElement>(null);
  const saver = useRef<HTMLButtonElement>(null);
  // Chosen here, Use this CV stays in its place as Undo, as Mark as sent
  // does: whether it is chosen is the document's to say, so the one control
  // stands through the write and the keyboard stays on it. A choice that
  // deleted another CV has no way back, so none is offered.
  const [takesBack, setTakesBack] = useState(waiting);
  // Sent, the copy is no longer a choice to take back: the send is.
  const chosen = takesBack && !waiting && sentAt === null;
  // The question keeps the CV it was asked about: what the role holds may
  // change under it, and the answer is for the file it names.
  const [below, setBelow] = useState<"changes" | { about: ApplicationDocument; since: boolean } | null>(null);
  const question = below === "changes" ? null : below;
  const asker = useRef<HTMLButtonElement>(null);
  // The CV a refused choice named, until the role's read shows the one it
  // holds: the question is then asked about that one.
  const [refused, setRefused] = useState<{ named: number | null } | null>(null);
  if (refused && waiting && displaces && displaces.id !== refused.named) {
    setRefused(null);
    setBelow({ about: displaces, since: true });
  }
  const choosing = useRef(false);
  const { toast } = useToast();
  const open = useRef(false);
  useEffect(() => {
    open.current = true;
    return () => { open.current = false; };
  }, []);
  const choose = async (on: boolean, over: ApplicationDocument | null = null) => {
    if (choosing.current) return;
    choosing.current = true;
    const deletes = on && over !== null;
    if (on) setTakesBack(!deletes);
    try {
      const landed = await (on ? onChoose(over?.id ?? null) : onUnchoose());
      // Another CV was chosen since the question was asked, or the page read:
      // it is asked again about that one, or a message says so where the
      // reader has closed meanwhile.
      if (landed === "held") {
        if (!open.current) toast({ key: "applications", tone: "error", text: applicationsCvUseFailed() });
        setBelow(null);
        setRefused({ named: over?.id ?? null });
        use.current?.focus();
      }
      if (landed !== true) return;
      setBelow(null);
      if (deletes) saver.current?.focus();
    } finally {
      choosing.current = false;
    }
  };
  const leaveBelow = () => {
    setBelow(null);
    (below === "changes" ? asker : use).current?.focus();
  };
  const assistants = useAssistants(below === "changes");
  const keep = () => {
    setConfirming(false);
    bin.current?.focus();
  };
  const { state, when } = documentState(doc, sentAt, waiting, now);
  const draft = sentAt === null && !waiting;
  // The question is about a draft: once the copy is sent it no longer stands.
  const asking = confirming && (draft || waiting) && !said;
  // While the question is open, Escape leaves just that.
  useEscapeLayer(asking, keep);
  useEscapeLayer(waiting && below !== null, leaveBelow);
  return (
    <Dialog isOpen onClose={onClose} label={doc.filename} width={720} surface="solid" className="app-overlay app-cv-reader">
      <div className="app-cv-reader-head">
        <p className="app-cv-reader-title">
          <span className="app-cv-state">{state}</span>
          <span className="app-cv-when">{when}</span>
        </p>
        {(waiting || chosen) && (
          <Button
            ref={use}
            variant={chosen ? "ghost" : "primary"}
            size="sm"
            onClick={(event) => {
              // Undo takes this button's place as the choice lands, and the
              // second press of a double click is not for it.
              if (event.detail > 1) return;
              setConfirming(false);
              if (chosen) void choose(false);
              else if (displaces) setBelow({ about: displaces, since: false });
              else void choose(true);
            }}
          >
            {chosen && <Icon name="undo" size={16} />}
            {chosen ? applicationsCvMarkSentUndo() : applicationsCvUse()}
          </Button>
        )}
        {waiting && (
          <Button
            ref={asker}
            variant="ghost"
            size="sm"
            aria-expanded={below === "changes"}
            onClick={() => {
              setConfirming(false);
              setBelow(below === "changes" ? null : "changes");
            }}
          >
            {applicationsCvAskChanges()}
          </Button>
        )}
        {applied && !waiting && (said !== null || draft) && (
          <Button variant="ghost" size="sm" disabled={settling} onClick={() => void mark()}>
            <Icon name={said ? "undo" : "send"} size={16} />
            {said ? applicationsCvMarkSentUndo() : applicationsDocumentsMarkSent({ held })}
          </Button>
        )}
        {draft && !said && !chosen && (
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
        {submission && (
          <Button variant="ghost" size="sm" title={posting ? undefined : applicationsPostingThenSay({ day: sentDay })} onClick={() => setTurned(!turned)}>
            {posting ? words.name() : applicationsPostingThen()}
          </Button>
        )}
        {!posting && (
          <Button ref={saver} variant="ghost" size="sm" disabled={!file} onClick={() => file && saveFile(file.blob, doc.filename)}>
            <Icon name="download" size={16} />
            {applicationsCvDownload()}
          </Button>
        )}
        {(draft || waiting) && !said && (
          <Button
            ref={bin}
            variant="icon"
            size="sm"
            disabled={pending}
            aria-label={words.discardLabel()}
            onClick={() => {
              setBelow(null);
              setConfirming(true);
            }}
          >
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
      {waiting && question && (
        <div className="app-comment-confirm app-cv-reader-confirm" role="group" aria-label={displaceWords(question)}>
          <span role={question.since ? "alert" : undefined}>{displaceWords(question)}</span>
          <Button variant="ghost" size="sm" onClick={leaveBelow}>{applicationsInterviewCancel()}</Button>
          <Button variant="danger" size="sm" onClick={() => void choose(true, question.about)}>{applicationsCvUse()}</Button>
        </div>
      )}
      {waiting && below === "changes" && assistants && (
        <div className="app-cv-reader-changes" role="group" aria-label={applicationsCvAskChanges()}>
          <p>{applicationsCvChangesSay({ adds: assistants.adds ? "yes" : "no" })}</p>
          <HandOff
            aside
            sentence={applicationsCvChangesSentence({ id: jobId, title: inSentence(role.title), company: inSentence(companyName(role.company)) })}
            hosts={assistants.hosts}
          />
        </div>
      )}
      <div className="app-cv-reader-body" data-shown={posting ? (sentPosting.data ? "posting" : undefined) : file?.shown.kind}>
        {posting ? (
          <SentPosting submission={posting} day={sentDay} read={sentPosting} />
        ) : !file ? (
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

/** Where a document stands in the role's documents: its row, the application
 *  it went with, or none for a draft, and whether it waits for the person. */
type Placed = { doc: ApplicationDocument; submission: ApplicationSubmission | null; waiting: boolean };

function place(documents: ApplicationDocuments, id: number): Placed | null {
  const draft = documents.drafts.find((d) => d.id === id);
  if (draft) return { doc: draft, submission: null, waiting: false };
  const waiting = documents.for_review.find((d) => d.id === id);
  if (waiting) return { doc: waiting, submission: null, waiting: true };
  for (const submission of documents.submissions) {
    const doc = submission.documents.find((d) => d.id === id);
    if (doc) return { doc, submission, waiting: false };
  }
  return null;
}

/** The document a reader is open on, and whether it waited when last seen. */
type Reading = { id: number; kind: DocumentKind; waiting: boolean };

/** The document the reader shows: the one opened, wherever it now stands; a
 *  draft put aside by its replacement gives way to the draft of its kind. One
 *  that waited gives way to nothing: what took its place is not what the
 *  person was reading, and Use this CV would choose it unread. */
function shownIn(documents: ApplicationDocuments, reading: Reading | null): Placed | null {
  if (!reading) return null;
  const found = place(documents, reading.id);
  if (found || reading.waiting) return found;
  const draft = documents.drafts.find((d) => d.kind === reading.kind);
  return draft ? { doc: draft, submission: null, waiting: false } : null;
}

/** The document a reader shows, followed as it moves: held by its own id once
 *  it took another's place, so the reader stays on that copy when it is sent
 *  and no draft of its kind is left. One that is gone closes the reader, or
 *  the control that opened it would open nothing again. */
function useReading(documents: ApplicationDocuments, reading: Reading | null, follow: (next: Reading | null) => void): Placed | null {
  const shown = shownIn(documents, reading);
  const id = shown?.doc.id;
  const waiting = shown?.waiting ?? false;
  useEffect(() => {
    if (!reading) return;
    if (id === undefined) follow(null);
    else if (id !== reading.id || waiting !== reading.waiting) follow({ id, kind: reading.kind, waiting });
  });
  return shown;
}

/** The writes a reader makes. Each resolves true once it has landed. */
export interface DocumentWrites {
  onKeep: (kind: DocumentKind, file: File, replaces: ApplicationDocument | null) => Promise<boolean>;
  onSend: () => Promise<boolean>;
  onTakeBack: (submission: ApplicationSubmission) => Promise<boolean>;
  onDiscard: (doc: ApplicationDocument) => Promise<boolean>;
  /** `replaces` is the CV the person sees it take the place of. */
  onChoose: (doc: ApplicationDocument, replaces: number | null) => Promise<Chosen>;
  onUnchoose: (doc: ApplicationDocument) => Promise<boolean>;
}

/** The role's current CV open to read, from the step or the posting's end,
 *  where no page of it is on screen. It stays on the CV it opened on. */
export function CvReader({ jobId, role, documents, orSent = false, applied, now, onClose, onKeep, onSend, onTakeBack, onDiscard, onChoose, onUnchoose }: DocumentWrites & {
  jobId: number;
  role: DocumentRole;
  documents: ApplicationDocuments;
  /** With no CV to send, the one that went is read: the CV tab shows it. */
  orSent?: boolean;
  applied: boolean;
  now: Date;
  onClose: () => void;
}) {
  const [reading, setReading] = useState<Reading | null>(() => {
    const went = orSent ? sentCv(documents) : null;
    const cv = currentCv(documents) ?? (went && { doc: went.doc, waiting: false });
    return cv && { id: cv.doc.id, kind: cv.doc.kind, waiting: cv.waiting };
  });
  const [busy, setBusy] = useState(false);
  const opened = useReading(documents, reading, (next) => {
    if (next) setReading(next);
    else onClose();
  });
  // Opened on a role with no CV there is nothing to follow, and the control
  // that opened it would open nothing again.
  useEffect(() => {
    if (!reading) onClose();
  }, [reading, onClose]);
  if (!opened) return null;
  return (
    <DocumentReader
      key={opened.doc.id}
      jobId={jobId}
      role={role}
      doc={opened.doc}
      submission={opened.submission}
      waiting={opened.waiting}
      displaces={putAside(documents, opened.doc)}
      applied={applied}
      pending={busy}
      settling={busy}
      held={heldOf(documents.drafts)}
      now={now}
      onClose={onClose}
      onChoose={(replaces) => onChoose(opened.doc, replaces)}
      onUnchoose={() => onUnchoose(opened.doc)}
      onMarkSent={onSend}
      onUndoSent={async () => {
        const sent = place(documents, opened.doc.id)?.submission;
        return sent ? onTakeBack(sent) : false;
      }}
      onReplace={(file) => {
        setBusy(true);
        void onKeep(opened.doc.kind, file, opened.doc).finally(() => setBusy(false));
      }}
      onDiscard={() => {
        onClose();
        void onDiscard(opened.doc);
      }}
    />
  );
}

/**
 * The CV and cover letter kept with the role, under Pipeline in the side
 * column. A CV the person's assistant made waits beside the one they chose,
 * named CV draft with no mark, at any stage; while one waits and none is
 * chosen, its page stands where the empty one would. While the role is prepared or applied to, two pages side by side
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
export function DocumentsSection({ jobId, role, documents, preparing, applied, now, column, onKeep, onSend, onTakeBack, onDiscard, onChoose, onUnchoose }: DocumentWrites & {
  jobId: number;
  role: DocumentRole;
  documents: ApplicationDocuments;
  /** The role is being prepared for an application: the empty pages take files. */
  preparing: boolean;
  /** The role is applied to: the empty pages still take files, and the
   *  reader marks the drafts sent. */
  applied: boolean;
  now: Date;
  /** The side column the history opens across. */
  column: HTMLElement | null;
}) {
  const { toast } = useToast();
  const { drafts, submissions, for_review: waiting } = documents;
  // The kinds whose file is on its way: a CV and a letter can be sent at once.
  const [busy, setBusy] = useState<ReadonlySet<DocumentKind>>(() => new Set());
  const [adding, setAdding] = useState(false);
  const [reading, setReading] = useState<Reading | null>(null);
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
  const pageOf = (kind: DocumentKind) => `${[...drafts, ...waiting].filter((d) => d.kind === kind).map((d) => d.id).join() || "-"}:${adding}`;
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
  // The kind whose page takes the keyboard back as a reader closes: the page
  // that opened it may be gone, its document replaced, chosen or put back.
  const returnTo = useRef<DocumentKind | null>(null);
  const open = (doc: ApplicationDocument) => {
    setReading({ id: doc.id, kind: doc.kind, waiting: waiting.some((one) => one.id === doc.id) });
  };
  useEffect(() => {
    const kind = returnTo.current;
    if (reading || !kind) return;
    returnTo.current = null;
    // Only where the dialog could hand the keyboard back to nothing.
    if (document.activeElement && document.activeElement !== document.body) return;
    box.current?.querySelector<HTMLElement>(`[data-kind="${kind}"] .ui-file-sheet`)?.focus();
  }, [reading]);

  const opened = useReading(documents, reading, setReading);

  // The stages an empty page takes a file at.
  const takes = preparing || applied;
  const showDrafts = drafts.length > 0 || adding || (!latest && takes);
  if (!showDrafts && !latest && waiting.length === 0) return null;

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
  const waitingPage = (doc: ApplicationDocument) => (
    <div className="app-docs-slot" data-kind={doc.kind} data-waiting="" key={doc.id}>
      <FilePage
        label={applicationsCvDraftOpen()}
        note={applicationsCvDraftWaits()}
        onOpen={() => open(doc)}
        corner={{ label: WORDS[doc.kind].downloadLabel(), onPress: () => void download(doc) }}
      />
      <p className="app-cv-text">
        <span className="app-cv-state">{applicationsCvDraft()}</span>
      </p>
    </div>
  );
  const page = (doc: ApplicationDocument, sentAt: string | null) => (
    <div className="app-docs-slot" data-kind={doc.kind} key={doc.id}>
      <FilePage
        label={WORDS[doc.kind].open()}
        note={documentState(doc, sentAt, false, now).state}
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
          {KINDS.map((kind) => {
            const waits = waiting.filter((d) => d.kind === kind);
            const draft = drafts.find((d) => d.kind === kind);
            const sent = showDrafts ? undefined : latest?.documents.find((d) => d.kind === kind);
            const empty = showDrafts && !draft && waits.length === 0;
            return (
              <Fragment key={kind}>
                {draft && page(draft, null)}
                {sent && page(sent, latest!.sent_at)}
                {empty && (
                  <div className="app-docs-slot" data-kind={kind}>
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
                )}
                {waits.map(waitingPage)}
              </Fragment>
            );
          })}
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
          role={role}
          doc={opened.doc}
          submission={opened.submission}
          waiting={opened.waiting}
          displaces={putAside(documents, opened.doc)}
          onChoose={(replaces) => onChoose(opened.doc, replaces)}
          onUnchoose={() => onUnchoose(opened.doc)}
          applied={applied}
          pending={busy.has(opened.doc.kind)}
          settling={busy.size > 0}
          held={heldOf(documents.drafts)}
          now={now}
          onClose={() => {
            returnTo.current = opened.doc.kind;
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
