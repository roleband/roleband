import { useCallback, useRef } from "react";
import { api, ApiError, type NotesVersion, type ActivityItem, type ApplicationDetail, type ApplicationDocument, type ApplicationDocuments, type ApplicationSubmission, type ApplicationInterview, type ApplicationProposal, type ApplicationStep, type DocumentKind, type InterviewWrite } from "../../api";
import { errorText } from "../../api/errorText";
import { useJobWorkspace } from "../../context/JobWorkspace";
import { useAsyncResource, useRefetchOn } from "../../hooks/useAsyncResource";
import { useVisibleInterval } from "../../hooks/useVisibleInterval";
import { useToast } from "../../ui";
import {
  applicationsCommentDeleteFailed,
  applicationsCommentFailed,
  applicationsCvAddFailed,
  applicationsCvDiscardFailed,
  applicationsCvUnsentFailed,
  applicationsCvUseFailed,
  applicationsDocumentsSentFailed,
  applicationsInterviewDeleteFailed,
  applicationsLetterAddFailed,
  applicationsLetterDiscardFailed,
  applicationsUpnextDone,
  applicationsUpnextOutcomeSet,
} from "../../copy/gen/applications";
import { withStep, withoutStep, type StepFields } from "./board";
import { chosenByTick, cvChosen, cvUnchosen, documentDiscarded, stepDone, stepReopened } from "./cvStep";
import { OUTCOME_LABEL } from "./interviewWords";
import type { NotesSaved } from "./NotesEditor";
import { ROLE_POLL_MS, type PostingApplication } from "./usePostingApplication";
import type { PostingPursuit } from "./useRoleWrite";
import { cvChanged, useQuickChange } from "./useQuickChange";
import { stepWords } from "./stepWords";

const NO_ACTIVITY: readonly ActivityItem[] = [];

export interface PostingWorkspaceActions {
  /** The application's feed; read only while the Workspace shows. */
  activity: readonly ActivityItem[];
  /** Why the feed could not be read, while there is none to show. */
  activityFailed: Error | null;
  retryActivity: () => void;
  setPriority: (priority: number) => Promise<boolean>;
  addStep: (text: string, due: string | null) => Promise<boolean>;
  editStep: (step: ApplicationStep, text: string, due: string | null) => Promise<boolean>;
  finishStep: (step: ApplicationStep) => void;
  /** Puts a step that is done back among the open ones. */
  reopenStep: (step: ApplicationStep) => Promise<boolean>;
  /** Takes a step off the role for good, open or done. */
  removeStep: (step: ApplicationStep) => Promise<boolean>;
  setOutcome: (interview: ApplicationInterview, outcome: NonNullable<ApplicationInterview["outcome"]>) => void;
  /** Keeps a round's ticked preparation, painted at once. */
  setPrepared: (interview: ApplicationInterview, prepared: string[]) => void;
  /** Answers a proposal: accepting changes the rounds as it says, dismissing
   *  leaves them. It leaves the page at once either way. */
  answerProposal: (proposal: ApplicationProposal, answer: "accept" | "dismiss") => void;
  saveNotes: (notes: string, was: string, putBack?: boolean) => Promise<NotesSaved>;
  notesVersions: () => Promise<NotesVersion[]>;
  addComment: (body: string) => Promise<boolean>;
  editComment: (id: number, body: string) => Promise<boolean>;
  deleteComment: (id: number) => Promise<boolean>;
  addInterview: (interview: InterviewWrite) => Promise<boolean>;
  saveInterview: (id: number, interview: InterviewWrite) => Promise<boolean>;
  deleteInterview: (id: number) => Promise<boolean>;
  /** Keeps a CV or letter the person chose as the role's draft of its kind,
   *  in place of `replaces`; a refusal says why. */
  keepDocument: (kind: DocumentKind, file: File, replaces: ApplicationDocument | null) => Promise<boolean>;
  /** Marks the role's drafts sent with an application. */
  sendDrafts: () => Promise<boolean>;
  /** Takes a send back: its copies are the role's drafts again. */
  takeBack: (submission: ApplicationSubmission) => Promise<boolean>;
  discardDraft: (doc: ApplicationDocument) => Promise<boolean>;
  /** The CV the person's assistant made is the one to send, in place of the
   *  one `replaces` names, the one they saw it take the place of. */
  chooseDraft: (doc: ApplicationDocument, replaces: number | null) => Promise<Chosen>;
  /** It waits for the person again. */
  unchooseDraft: (doc: ApplicationDocument) => Promise<boolean>;
}

/** Whether a choice landed. `held`: the role has another CV to send than the
 *  one named, which the choice would delete, so the person is asked first. */
export type Chosen = boolean | "held";

/** The largest file the engine keeps as a CV or letter; a larger one is
 *  refused here, before its bytes are read. */
const MAX_DOCUMENT_BYTES = 10 * 1024 * 1024;

/** A file's bytes as base64, the API taking JSON bodies only. */
function base64Of(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).replace(/^data:[^,]*,/, ""));
    reader.onerror = () => reject(reader.error ?? new Error("the file could not be read"));
    reader.readAsDataURL(file);
  });
}

/**
 * The writes of a role's Workspace, on the posting's own read of its
 * application. Every write paints at once where it can; a failure says so and
 * reads again, so the posting never shows what the server refused. Pursuit
 * writes (steps, priority, notes, an interview's outcome) and the comments
 * and interviews beside them go through the save command, whose announcement
 * makes the application and the feed read again, once each, with the board
 * and every other reader of the role.
 */
export function usePostingWorkspace(
  application: PostingApplication,
  { showing, paintNotes, startPursuit }: {
    /** The Workspace is on screen, so its feed is read. */
    showing: boolean;
    /** Paints the posting's own copy of the notes, if it is that role's. */
    paintNotes: (jobId: number, notes: string | null) => void;
    /** Gives the posting the pursuit the role's first pursuit write made. */
    startPursuit: (pursuit: PostingPursuit) => void;
  },
): PostingWorkspaceActions {
  const { toast } = useToast();
  const { favVersion } = useJobWorkspace();
  const { card, detail, paintDetail, rereadRole, writeRole } = application;
  const jobId = card?.job_id ?? null;
  const openJob = useRef(jobId);
  openJob.current = jobId;

  // Keyed on the role alone: showing the Workspace again keeps the answer it
  // had while the feed reads once more.
  const feed = useAsyncResource(
    (signal) => (jobId != null && showing ? api.activity(jobId, signal) : Promise.resolve(null)),
    [jobId],
  );
  const { refresh: refreshFeed } = feed;
  const readFeed = useCallback(
    () => (showing ? refreshFeed({ preserveData: true }) : Promise.resolve()),
    [showing, refreshFeed],
  );
  // The feed's owners: the Workspace coming on screen, a write that landed, and
  // the same interval the role is read at for what the person's assistant did.
  // The interval waits for a feed that is held: a read would drop the words of
  // one that failed, and Try again with them, and start a slow first one over.
  useRefetchOn(showing, readFeed);
  useRefetchOn(favVersion, readFeed);
  useVisibleInterval(readFeed, ROLE_POLL_MS, { enabled: showing && feed.data != null, leading: false });

  /** The application and the feed of `target`, if it is still the open role. */
  const readBoth = useCallback(
    async (target: number) => {
      if (openJob.current !== target) return;
      await Promise.all([rereadRole(target), readFeed()]);
    },
    [rereadRole, readFeed],
  );
  const change = useQuickChange(readBoth);

  const paintApplication = useCallback(
    (paint: (current: ApplicationDetail["application"]) => Partial<ApplicationDetail["application"]>) =>
      paintDetail((current) => ({ ...current, application: { ...current.application, ...paint(current.application) } })),
    [paintDetail],
  );

  /** Paints the open steps and the done ones together, as a step moves
   *  between them. */
  const paintSteps = useCallback(
    (
      open: (current: ApplicationDetail["application"]) => StepFields,
      done: (current: readonly ApplicationStep[]) => ApplicationStep[],
    ) =>
      paintDetail((current) => ({
        ...current,
        application: { ...current.application, ...open(current.application) },
        done_steps: done(current.done_steps),
      })),
    [paintDetail],
  );

  /** One pursuit write through the role's save command: paint, send. True
   *  when it saved; a failure says so and reads again. */
  const stepWrite = useCallback(
    async (send: () => Promise<unknown>, paint?: () => void): Promise<boolean> => {
      if (!card) return false;
      return change({ jobId: card.job_id, title: card.title, paint, send: () => writeRole(card, send) });
    },
    [card, change, writeRole],
  );

  /** A priority the person picks is a chosen one, whatever its number. */
  const setPriority = useCallback(
    (priority: number) =>
      jobId == null
        ? Promise.resolve(false)
        : stepWrite(
          () => api.setPursuit(jobId, { priority }),
          () => paintApplication(() => ({ priority, priority_set: true })),
        ),
    [jobId, stepWrite, paintApplication],
  );

  const addStep = useCallback(
    (text: string, due: string | null) => (jobId == null ? Promise.resolve(false) : stepWrite(() => api.addStep(jobId, { text, due }))),
    [jobId, stepWrite],
  );

  /** A changed step is painted at once, in its place in the order. */
  const editStep = useCallback(
    (step: ApplicationStep, text: string, due: string | null) => {
      if (jobId == null) return Promise.resolve(false);
      return stepWrite(
        () => api.updateStep(jobId, step.id, { text, due }),
        () => paintApplication((current) => withStep(current, { ...step, text, due })),
      );
    },
    [jobId, stepWrite, paintApplication],
  );

  const removeStep = useCallback(
    (step: ApplicationStep) => {
      if (jobId == null) return Promise.resolve(false);
      return stepWrite(
        () => api.deleteStep(jobId, step.id),
        () => paintSteps((current) => withoutStep(current, step.id), (done) => done.filter((one) => one.id !== step.id)),
      );
    },
    [jobId, stepWrite, paintSteps],
  );

  /** Paints what a write answered, on the role the write was made on alone. */
  const paintRole = useCallback(
    (jobId: number, paint: (current: ApplicationDetail) => ApplicationDetail) =>
      paintDetail((current) => (current.application.job_id === jobId ? paint(current) : current)),
    [paintDetail],
  );

  const reopenStep = useCallback(
    (step: ApplicationStep) => {
      if (jobId == null) return Promise.resolve(false);
      return stepWrite(
        async () => {
          const { step: opened, documents } = await api.updateStep(jobId, step.id, { done: false });
          paintRole(jobId, (current) => stepReopened(current, opened, documents));
        },
        () => paintSteps(
          (current) => withStep(current, { ...step, done_at: null }),
          (done) => done.filter((one) => one.id !== step.id),
        ),
      );
    },
    [jobId, stepWrite, paintSteps, paintRole],
  );

  /** A step is done: it moves to the done steps, latest first, and its toast
   *  opens it again. Review your CV is done by choosing the CV this page
   *  shows, by its id: the engine refuses one another draft has replaced, and
   *  says which step the choice finished, so that one shows once it landed.
   *  Any other tick chooses nothing, whatever has landed since the role was
   *  read. */
  const finishStep = useCallback((step: ApplicationStep) => {
    if (!card) return;
    const cv = detail && chosenByTick(detail.documents, step);
    void change({
      jobId: card.job_id,
      title: card.title,
      paint: cv ? undefined : () => paintDetail((current) => stepDone(current, step, new Date().toISOString())),
      send: () => writeRole(card, async () => {
        if (!cv) return api.updateStep(card.job_id, step.id, { done: true });
        const { documents, step: finished } = await api.chooseDraft(card.job_id, cv.id, { replaces: null });
        paintRole(card.job_id, (current) => cvChosen(current, documents, finished));
      }),
      undo: () => writeRole(card, async () => {
        if (!cv) {
          const { step: opened, documents } = await api.updateStep(card.job_id, step.id, { done: false });
          paintRole(card.job_id, (current) => stepReopened(current, opened, documents));
          return;
        }
        const { documents } = await api.unchooseDraft(card.job_id, cv.id);
        paintRole(card.job_id, (current) => cvUnchosen(current, documents, step.id));
      }),
      text: applicationsUpnextDone({ step: stepWords(step) }),
      refused: cvChanged(card.title),
    });
  }, [card, detail, change, writeRole, paintDetail, paintRole]);

  /** How a round went, in one click; its toast takes it back. */
  const setOutcome = useCallback(
    (interview: ApplicationInterview, outcome: NonNullable<ApplicationInterview["outcome"]>) => {
      if (!card) return;
      const was = interview.outcome;
      void change({
        jobId: card.job_id,
        title: card.title,
        paint: () => paintDetail((current) => ({
          ...current,
          interviews: current.interviews.map((one) => (one.id === interview.id ? { ...one, outcome } : one)),
        })),
        send: () => writeRole(card, () => api.updateInterview(card.job_id, interview.id, { outcome })),
        undo: () => writeRole(card, () => api.updateInterview(card.job_id, interview.id, { outcome: was })),
        text: applicationsUpnextOutcomeSet({ label: interview.label, outcome: OUTCOME_LABEL[outcome]() }),
      });
    },
    [card, change, writeRole, paintDetail],
  );

  const setPrepared = useCallback(
    (interview: ApplicationInterview, prepared: string[]) => {
      if (!card) return;
      void stepWrite(
        () => api.updateInterview(card.job_id, interview.id, { prepared }),
        () => paintDetail((current) => ({
          ...current,
          interviews: current.interviews.map((one) => (one.id === interview.id ? { ...one, prepared } : one)),
        })),
      );
    },
    [card, stepWrite, paintDetail],
  );

  /** The proposals whose answer is on its way: a second press waits for the first. */
  const answering = useRef(new Set<number>());

  /** An answered proposal leaves the list, and the round it added or
   *  changed shows as the engine answered it, before the role reads again: a
   *  read that fails keeps the application last read. A proposal whose answer
   *  failed stays, to be answered again; one already answered (from another
   *  window, or a press the page did not see land) leaves, and the role's
   *  next read brings what that answer did. */
  const answerProposal = useCallback(
    (proposal: ApplicationProposal, answer: "accept" | "dismiss") => {
      if (!card || answering.current.has(proposal.id)) return;
      const jobId = card.job_id;
      answering.current.add(proposal.id);
      void stepWrite(async () => {
        let round: ApplicationInterview | null = null;
        try {
          const answered = answer === "accept"
            ? await api.acceptProposal(jobId, proposal.id, proposal.fields)
            : await api.dismissProposal(jobId, proposal.id);
          round = answered.interview ?? null;
        } catch (error) {
          if (!(error instanceof ApiError && error.code === "proposal-answered")) throw error;
        }
        paintRole(jobId, (current) => {
          const interviews = round == null
            ? current.interviews
            : current.interviews.some((one) => one.id === round.id)
              ? current.interviews.map((one) => (one.id === round.id ? round : one))
              : [...current.interviews, round];
          return { ...current, interviews, proposals: current.proposals.filter((one) => one.id !== proposal.id) };
        });
      }).finally(() => answering.current.delete(proposal.id));
    },
    [card, stepWrite, paintRole],
  );

  /** The notes live on the pursuit, which the posting's own read carries.
   *  They are saved over the text the page started from: notes written
   *  elsewhere meanwhile come back for the page to merge, never written over. */
  const saveNotes = useCallback(
    async (notes: string, was: string, putBack = false): Promise<NotesSaved> => {
      if (!card) return false;
      const value = notes.trim() ? notes : null;
      let moved: string | null = null;
      // The page's last save can go out after another role opened, as the
      // page closes: it paints only the role it was written on.
      const paint = () => {
        if (openJob.current === card.job_id) paintNotes(card.job_id, value);
      };
      const send = async () => {
        try {
          const answer = await api.setPursuit(card.job_id, { notes: value, notes_was: was, ...(putBack ? { notes_put_back: true } : {}) });
          // A role starred alone has no pursuit to paint until this one: the
          // posting takes it from the answer. One made by a write still in
          // flight when these notes were painted holds none, so they are
          // painted again.
          startPursuit(answer.pursuit);
          paint();
        } catch (error) {
          if (!(error instanceof ApiError && error.code === "notes-moved")) throw error;
          moved = String(error.params.current ?? "");
        }
      };
      const saved = await stepWrite(send, paint);
      return moved != null ? { current: moved } : saved;
    },
    [card, stepWrite, paintNotes, startPursuit],
  );

  const notesVersions = useCallback(
    async (): Promise<NotesVersion[]> => (card ? (await api.notesVersions(card.job_id)).versions : []),
    [card],
  );

  /** A comment, interview or document write, in order with the role's
   *  others; its announcement reads the role again everywhere it shows. True
   *  when it saved. A refusal says why in the engine's words for it, and any
   *  other failure in `failed`. An interview's form says a failure itself, so
   *  it is not told. */
  const send = useCallback(
    async (call: (jobId: number) => Promise<unknown>, failed: string | null): Promise<boolean> => {
      if (!card) return false;
      try {
        await writeRole(card, () => call(card.job_id));
      } catch (caught) {
        if (failed) toast({ key: "applications", tone: "error", text: errorText(caught, failed) });
        return false;
      }
      return true;
    },
    [card, writeRole, toast],
  );
  const addComment = useCallback(
    (body: string) => send((job) => api.addComment(job, body), applicationsCommentFailed()),
    [send],
  );
  const editComment = useCallback(
    (id: number, body: string) => send((job) => api.editComment(job, id, body), applicationsCommentFailed()),
    [send],
  );
  const deleteComment = useCallback(
    (id: number) => send((job) => api.deleteComment(job, id), applicationsCommentDeleteFailed()),
    [send],
  );
  const addInterview = useCallback(
    (interview: InterviewWrite) => send((job) => api.addInterview(job, interview), null),
    [send],
  );
  const saveInterview = useCallback(
    (id: number, interview: InterviewWrite) => send((job) => api.updateInterview(job, id, interview), null),
    [send],
  );
  const deleteInterview = useCallback(
    (id: number) => send((job) => api.deleteInterview(job, id), applicationsInterviewDeleteFailed()),
    [send],
  );

  /** Paints the documents a document write leaves the role with, as the
   *  engine answered them, on the role the write was made on. The
   *  announcement reads the role again, but a read that fails keeps the
   *  application last read, and the page would show them as they were. */
  const paintDocuments = useCallback(
    (jobId: number, documents: ApplicationDocuments) => paintRole(jobId, (current) => ({ ...current, documents })),
    [paintRole],
  );
  /** The document writes go in order with the role's others, and their
   *  announcement reads the role again: the step a kept CV ticks with it. A
   *  refusal says why, in the engine's words for it. */
  const keepDocument = useCallback(
    async (kind: DocumentKind, file: File, replaces: ApplicationDocument | null): Promise<boolean> => {
      if (!card) return false;
      try {
        if (file.size > MAX_DOCUMENT_BYTES) {
          throw new ApiError("too large", 422, "document-refused", { reason: "too_large" });
        }
        const content_base64 = await base64Of(file);
        await writeRole(card, async () => {
          const { documents } = await api.keepDocument(card.job_id, {
            kind, filename: file.name, content_base64, replaces: replaces?.id ?? null,
          });
          paintDocuments(card.job_id, documents);
        });
      } catch (caught) {
        const fallback = kind === "cv" ? applicationsCvAddFailed() : applicationsLetterAddFailed();
        toast({ key: "applications", tone: "error", text: errorText(caught, fallback) });
        return false;
      }
      return true;
    },
    [card, writeRole, toast, paintDocuments],
  );
  const sendDrafts = useCallback(
    () =>
      send(async (job) => {
        paintDocuments(job, (await api.sendDrafts(job)).documents);
      }, applicationsDocumentsSentFailed()),
    [send, paintDocuments],
  );
  const takeBack = useCallback(
    (submission: ApplicationSubmission) =>
      send(async (job) => {
        paintDocuments(job, (await api.takeBack(job, submission.id)).documents);
      }, applicationsCvUnsentFailed()),
    [send, paintDocuments],
  );
  const discardDraft = useCallback(
    (doc: ApplicationDocument) =>
      send(async (job) => {
        const { documents } = await api.discardDraft(job, doc.id);
        paintRole(job, (current) => documentDiscarded(current, documents));
      }, doc.kind === "cv" ? applicationsCvDiscardFailed() : applicationsLetterDiscardFailed()),
    [send, paintRole],
  );

  /** The step to review it is done with the choice, and leaves at once: one
   *  that stood until the role was read again would take the keyboard back
   *  from the closing reader, and go with it. Which step each choice finished
   *  is kept, for the Undo that opens it again. */
  const finished = useRef(new Map<number, number>());
  const chooseDraft = useCallback(
    async (doc: ApplicationDocument, replaces: number | null): Promise<Chosen> => {
      if (!card) return false;
      try {
        await writeRole(card, async () => {
          const { documents, step } = await api.chooseDraft(card.job_id, doc.id, { replaces });
          if (step) finished.current.set(doc.id, step.id);
          else finished.current.delete(doc.id);
          paintRole(card.job_id, (current) => cvChosen(current, documents, step));
        });
      } catch (caught) {
        if (caught instanceof ApiError && caught.code === "document-held") return "held";
        toast({ key: "applications", tone: "error", text: errorText(caught, applicationsCvUseFailed()) });
        return false;
      }
      return true;
    },
    [card, writeRole, toast, paintRole],
  );
  const unchooseDraft = useCallback(
    (doc: ApplicationDocument) =>
      send(async (job) => {
        const { documents } = await api.unchooseDraft(job, doc.id);
        paintRole(job, (current) => cvUnchosen(current, documents, finished.current.get(doc.id) ?? null));
      }, applicationsCvUnsentFailed()),
    [send, paintRole],
  );

  return {
    activity: feed.data?.items ?? NO_ACTIVITY,
    // The first read lands in `error`, or in `refreshError` when the
    // Workspace came on screen after the hook began. A feed already held stays.
    activityFailed: feed.data ? null : (feed.error ?? feed.refreshError),
    retryActivity: () => void readFeed(),
    setPriority,
    addStep,
    editStep,
    finishStep,
    reopenStep,
    removeStep,
    setOutcome,
    setPrepared,
    answerProposal,
    saveNotes,
    notesVersions,
    addComment,
    editComment,
    deleteComment,
    addInterview,
    saveInterview,
    deleteInterview,
    keepDocument,
    sendDrafts,
    takeBack,
    discardDraft,
    chooseDraft,
    unchooseDraft,
  };
}
