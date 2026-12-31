import { Suspense, lazy, useCallback, useEffect, useState, type ReactNode } from "react";
import type { ApplicationInterview, InterviewWrite, Job } from "../../api";
import { useViewChoicesAnswered } from "../../hooks/viewChoices";
import { errorText } from "../../api/errorText";
import { applicationsCvReadFailed, applicationsWsLoadFailed } from "../../copy/gen/applications";
import type { StageSlug } from "../../copy/vocabulary";
import { AsyncBoundary, useToast } from "../../ui";
import { CvReader, DocumentsSection } from "./DocumentsSection";
import { currentCv, putAside } from "./cvStep";
import { hasCvTab, tabCv } from "./cvNotes";
import { PipelineSection } from "./PipelineSection";
import { PostingStage, type StageMenuAt } from "./PostingStage";
import type { RoleTab } from "./roleLink";
import { usePostingApplication } from "./usePostingApplication";
import { loadNotesEditor } from "./notesEditorChunk";
import { loadPostingWorkspace, postingWorkspaceNow } from "./postingWorkspaceChunk";
import { usePostingWorkspace } from "./usePostingWorkspace";
import type { PostingPursuit } from "./useRoleWrite";
import { notesToStartFrom } from "./interviewWords";
import { recordMoment } from "./recordDays";

/** The CV tab is a chunk of its own: a role with no CV made for it never loads it. */
const CvMain = lazy(() => import("./CvTab").then((tab) => ({ default: tab.CvMain })));
const CvAside = lazy(() => import("./CvTab").then((tab) => ({ default: tab.CvAside })));

const InterviewDialog = lazy(() => import("./InterviewDialogLazy"));

/** The stages before the person has applied: the employer's page is still
 *  where they apply. */
const BEFORE_APPLYING: ReadonlySet<StageSlug> = new Set(["saved", "researching", "networking"]);
/** The stages a role is prepared for an application in: the documents
 *  section's empty pages take a CV or letter the person made. */
const PREPARING: ReadonlySet<StageSlug> = new Set(["researching", "networking"]);
/** The stages of a role applied to, Accepted too: the empty page still takes
 *  a CV or letter, and the drafts can be marked sent. */
const APPLIED: ReadonlySet<StageSlug> = new Set(["applied", "interviewing", "offer", "accepted"]);

/** What the posting shows of its role's place in the pipeline. */
export interface PostingPipeline {
  /** The bar's control: the star off the board, the stage on it. */
  control: ReactNode;
  /** The Pipeline section of the side column; null off the board. */
  section: ReactNode;
  /** The person has applied, or the application has ended. */
  applied: boolean;
  /** The tab on screen for a role in the pipeline; null for one outside it,
   *  which has no tabs. */
  tab: RoleTab | null;
  /** The role has a CV tab: its assistant put a CV or notes on it. */
  cvTab: boolean;
  /** The main column of the person's own tabs: the Workspace, or the CV. */
  workspace: ReactNode;
  /** The CV made for the role: none to speak of, one the person's assistant
   *  made that waits for them since `when`, one they chose to send, or not
   *  known while the role could not be read. */
  cv: { state: "none" | "unread" | "ready" } | { state: "review"; when: string };
  /** Opens that CV to read, over the posting or the Workspace. */
  openCv: () => void;
  /** Reads the role whose CV is not known, then opens the CV it has, or calls
   *  `none` when it has none. A read that failed says so, and the next press
   *  asks again. */
  readCv: (none: () => void) => void;
  /** Starting the CV would move the role to Researching. */
  cvMoves: boolean;
  /** The person took the CV to their assistant: the role is being prepared. */
  startCv: () => void;
}

type Asking = { kind: "add" } | { kind: "edit"; interview: ApplicationInterview; at?: "notes" };

/** State that belongs to one role: it reads as unset for any other and is
 *  dropped once the role changes, so a dialog or menu opened on one role never
 *  carries over to the next, nor comes back on returning. A setter keeps the
 *  role it was made for: a save that lands late on the role left behind
 *  clears only that role's state, never what the next role has open. */
function useStateForJob<T>(jobId: number | null): [T | null, (value: T | null) => void] {
  const [held, setHeld] = useState<{ jobId: number | null; value: T } | null>(null);
  if (held && held.jobId !== jobId) setHeld(null);
  const set = useCallback(
    (value: T | null) => setHeld((current) => {
      if (value != null) return { jobId, value };
      return current && current.jobId !== jobId ? current : null;
    }),
    [jobId],
  );
  return [held && held.jobId === jobId ? held.value : null, set];
}

/** The Workspace's page, or null until its chunk is here. It is asked for as
 *  soon as the role is `wanted` to have one, while the posting is read, and
 *  again when the Workspace is `showing`: a chunk that did not load then is
 *  the page's failure to report, as any is. */
function usePostingWorkspacePage(wanted: boolean, showing: boolean) {
  const [Page, setPage] = useState(postingWorkspaceNow);
  const [failed, setFailed] = useState<unknown>(null);
  useEffect(() => {
    if (!wanted || Page) return;
    let waiting = true;
    loadPostingWorkspace().then(
      (loaded) => {
        if (waiting) setPage(() => loaded);
      },
      (error: unknown) => {
        if (waiting && showing) setFailed(error ?? new Error("the workspace did not load"));
      },
    );
    return () => {
      waiting = false;
    };
  }, [wanted, showing, Page]);
  if (showing && failed) throw failed;
  return Page;
}

/** A typed key belongs to the field it is typed into, and while a dialog is
 *  open over the posting the keyboard is the dialog's. The posting itself is
 *  a modal cover when it is opened over a page, so its own dialog does not
 *  count. */
function postingKey(event: KeyboardEvent): boolean {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return false;
  const over = Array.from(document.querySelectorAll('[aria-modal="true"]')).some((modal) => !modal.querySelector(".cover-scroll"));
  if (over) return false;
  const target = event.target as HTMLElement | null;
  return !(target?.isContentEditable || target?.closest("input, textarea, select"));
}

/**
 * The pipeline's part of a posting, composed into it by its route: the
 * posting knows nothing of stages, and the pipeline keeps its menu, its moves,
 * its interview form and the Workspace in one place.
 *
 * A role in the pipeline reads in tabs: the posting; the Workspace, the
 * person's own work on it; and the CV, once their assistant made one. The tab
 * asked for is the posting's unless the address names another. M opens the
 * stage menu and I adds an interview.
 */
export function usePostingPipeline(
  job: Job | null,
  { showSaved, paintPosting, paintNotes, startPursuit, rereadPosting, onSave, now, column, beside, tab: asked, onTab, onTailor }: {
    /** Paints the posting's star. */
    showSaved: (on: boolean) => void;
    /** Paints the posting's own copy of its stage. */
    paintPosting: (stage: StageSlug) => void;
    /** Paints the posting's own copy of the notes. */
    paintNotes: (jobId: number, notes: string | null) => void;
    /** Gives the posting the pursuit the role's first pursuit write made. */
    startPursuit: (pursuit: PostingPursuit) => void;
    /** Reads the posting again, after a write that failed. */
    rereadPosting: () => void;
    /** Saves a role that is not on the board. */
    onSave: () => void;
    now: Date;
    /** The side column the section sits in, for its history to open across. */
    column: HTMLElement | null;
    /** The room in the side column for the Workspace's short lists. */
    beside?: HTMLElement | null;
    /** The tab the address asks for. */
    tab: RoleTab | null;
    onTab: (tab: RoleTab) => void;
    /** Hands the role to the person's assistant, from the Tailor your CV step. */
    onTailor?: (at: HTMLElement) => void;
  },
): PostingPipeline {
  const application = usePostingApplication(job, { showSaved, paintPosting, startPursuit, rereadPosting });
  const { card, history, detail } = application;
  // Open on a CV, the tab stays while there is one: choosing a CV that came
  // without notes does not take the page away.
  // Asked for before the role is read, it is there to be on and to leave.
  const cvTab = detail ? hasCvTab(detail) || (asked === "cv" && tabCv(detail) != null) : asked === "cv";
  const noCv = asked === "cv" && detail != null && !cvTab;
  const tab: RoleTab | null = card ? (noCv ? "workspace" : asked ?? "posting") : null;
  const actions = usePostingWorkspace(application, { showing: tab === "workspace", paintNotes, startPursuit });
  // A role in the pipeline has a Workspace: its notes editor is asked for
  // while the posting is read, so it is there when the Workspace opens.
  const inPipeline = card != null;
  useEffect(() => {
    if (inPipeline) void loadNotesEditor().catch(() => undefined);
  }, [inPipeline]);
  const WorkspacePage = usePostingWorkspacePage(inPipeline, tab === "workspace");
  const arranged = useViewChoicesAnswered();
  // The Workspace's blocks lead the side column, over the Pipeline section
  // and the documents. Drawn before them, the section would be pushed down as
  // they arrive, and a press aimed at it would land on what took its place:
  // it waits for all the blocks wait for, and is drawn with them. A read that
  // failed brings no blocks, so nothing is waited for.
  const blocksComing = tab === "workspace" && (detail ? !(WorkspacePage && arranged) : application.load.loading);
  const jobId = job?.id ?? null;
  const [stageOpenAt, setStageOpenAt] = useStateForJob<StageMenuAt>(jobId);
  const [stageRow, setStageRow] = useState<HTMLButtonElement | null>(null);
  const [asking, setAsking] = useStateForJob<Asking>(jobId);
  const [readingCv, setReadingCv] = useStateForJob<true>(jobId);
  const [cvPoint, setCvPoint] = useStateForJob<string>(jobId);
  const openCv = useCallback(() => setReadingCv(true), [setReadingCv]);
  const { toast } = useToast();
  // A press on the CV of an unread role waits for the page's own read of it,
  // which a newer change to the role overtakes as it does any read.
  const { unread, readFailed, reread } = application;
  const [cvAsked, setCvAsked] = useStateForJob<{ none: () => void }>(jobId);
  const readCv = useCallback((none: () => void) => {
    setCvAsked({ none });
    void reread();
  }, [setCvAsked, reread]);
  useEffect(() => {
    if (!cvAsked) return;
    if (!unread) {
      setCvAsked(null);
      if (detail && currentCv(detail.documents)) openCv();
      else cvAsked.none();
    } else if (readFailed) {
      setCvAsked(null);
      toast({ key: "applications", tone: "error", text: errorText(readFailed, applicationsCvReadFailed()) });
    }
  }, [cvAsked, unread, readFailed, detail, setCvAsked, openCv, toast]);
  const closeCv = () => {
    setReadingCv(null);
    // The step a choice ticked has left the list, and the keyboard with it:
    // the CV's own page takes it.
    window.requestAnimationFrame(() => {
      if (document.activeElement && document.activeElement !== document.body) return;
      column?.querySelector<HTMLElement>('[data-kind="cv"] .ui-file-sheet, .app-cv-pages, .app-cv-file .ui-file-sheet')?.focus();
    });
  };

  const onBoard = card != null;
  useEffect(() => {
    if (!onBoard) return;
    const onKey = (event: KeyboardEvent) => {
      if (!postingKey(event)) return;
      const key = event.key.toLowerCase();
      if (key === "m") {
        event.preventDefault();
        setStageOpenAt("bar");
      } else if (key === "i") {
        event.preventDefault();
        setAsking({ kind: "add" });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onBoard, setStageOpenAt, setAsking]);

  // The form waits for its save and closes only once it has landed.
  const submitInterview = async (interview: InterviewWrite) => {
    const was = asking;
    if (!was) return false;
    const saved = was.kind === "add"
      ? await actions.addInterview(interview)
      : await actions.saveInterview(was.interview.id, interview);
    if (saved) setAsking(null);
    return saved;
  };

  const cv = detail ? currentCv(detail.documents) : null;
  // Until the application is read the tab holds its place; a failed read says
  // so and offers Try again.
  const waiting = <div className="jd-workspace-wait" aria-hidden="true" />;
  const workspace = tab === "workspace" && card && job && (
    <AsyncBoundary resource={application.load} failed={applicationsWsLoadFailed()} skeleton={waiting} empty={waiting}>
      {() => detail && (WorkspacePage
        ? (
          <WorkspacePage
            job={job}
            onShowPosting={() => onTab("posting")}
            card={card}
            detail={detail}
            notes={job.pursuit?.notes ?? null}
            activity={actions.activity}
            activityFailed={actions.activityFailed}
            onRetryActivity={actions.retryActivity}
            now={now}
            onAddStep={actions.addStep}
            onEditStep={actions.editStep}
            onFinishStep={actions.finishStep}
            onReopenStep={actions.reopenStep}
            onRemoveStep={actions.removeStep}
            onTailor={onTailor}
            onReview={openCv}
            onSaveNotes={actions.saveNotes}
            onLoadNotesVersions={actions.notesVersions}
            onAddInterview={() => setAsking({ kind: "add" })}
            onEditInterview={(interview, at) => setAsking({ kind: "edit", interview, at })}
            onOutcome={actions.setOutcome}
            onPrepared={actions.setPrepared}
            onProposal={actions.answerProposal}
            onAddComment={actions.addComment}
            onEditComment={actions.editComment}
            onDeleteComment={actions.deleteComment}
            side={beside}
          />
        )
        : waiting)}
    </AsyncBoundary>
  );

  const cvMain = tab === "cv" && card && (
    <AsyncBoundary resource={application.load} failed={applicationsWsLoadFailed()} skeleton={waiting} empty={waiting}>
      {() => detail && (
        <Suspense fallback={waiting}>
          <CvMain card={card} detail={detail} chosen={cvPoint} onChoose={setCvPoint} now={now} />
        </Suspense>
      )}
    </AsyncBoundary>
  );
  /** The person takes the CV on the tab as the one to send. One that would
   *  delete another they chose is asked about in the reader. */
  const useCv = async (): Promise<boolean> => {
    if (!cv) return false;
    if (detail && putAside(detail.documents, cv.doc)) {
      openCv();
      return false;
    }
    const chosen = await actions.chooseDraft(cv.doc, null);
    // Another window chose one since: the reader asks about it by name.
    if (chosen === "held") openCv();
    return chosen === true;
  };

  return {
    control: job
      ? <PostingStage application={application} onSave={onSave} openAt={stageOpenAt} onOpen={setStageOpenAt} row={stageRow} />
      : null,
    section: card && (
      <>
        {tab === "cv" && detail && (
          <Suspense fallback={null}>
            <CvAside
              key={card.job_id}
              card={card}
              detail={detail}
              chosen={cvPoint}
              now={now}
              onRead={openCv}
              onUse={useCv}
              onUndo={() => (cv ? actions.unchooseDraft(cv.doc) : Promise.resolve(false))}
            />
          </Suspense>
        )}
        {tab !== "cv" && !blocksComing && (
          <PipelineSection
            card={card}
            history={history}
            now={now}
            column={column}
            workspace={tab === "workspace"}
            stageOpen={stageOpenAt === "row"}
            onStage={() => setStageOpenAt(stageOpenAt === "row" ? null : "row")}
            stageRef={setStageRow}
            onPriority={(priority) => void actions.setPriority(priority)}
          />
        )}
        {tab === "workspace" && !blocksComing && detail && (
          <DocumentsSection
            key={card.job_id}
            jobId={card.job_id}
            role={card}
            documents={detail.documents}
            preparing={PREPARING.has(card.stage)}
            applied={APPLIED.has(card.stage)}
            now={now}
            column={column}
            onKeep={actions.keepDocument}
            onSend={actions.sendDrafts}
            onTakeBack={actions.takeBack}
            onDiscard={actions.discardDraft}
            onChoose={actions.chooseDraft}
            onUnchoose={actions.unchooseDraft}
          />
        )}
        {readingCv && detail && (
          <CvReader
            jobId={card.job_id}
            role={card}
            orSent={tab === "cv"}
            documents={detail.documents}
            applied={APPLIED.has(card.stage)}
            now={now}
            onClose={closeCv}
            onKeep={actions.keepDocument}
            onSend={actions.sendDrafts}
            onTakeBack={actions.takeBack}
            onDiscard={actions.discardDraft}
            onChoose={actions.chooseDraft}
            onUnchoose={actions.unchooseDraft}
          />
        )}
        {asking && (
          <Suspense fallback={null}>
            <InterviewDialog
              card={card}
              moving={false}
              interview={asking.kind === "edit" ? asking.interview : undefined}
              startAt={asking.kind === "edit" ? asking.at : undefined}
              startFrom={asking.kind === "edit" && detail ? notesToStartFrom(detail.interviews, asking.interview) : undefined}
              onCancel={() => setAsking(null)}
              onSubmit={submitInterview}
              onDelete={asking.kind === "edit"
                ? () => {
                  const id = asking.interview.id;
                  setAsking(null);
                  void actions.deleteInterview(id);
                }
                : undefined}
            />
          </Suspense>
        )}
      </>
    ),
    applied: card != null && !BEFORE_APPLYING.has(card.stage),
    tab,
    cvTab,
    workspace: workspace || cvMain || null,
    cv: !cv ? { state: application.unread ? "unread" : "none" } : cv.waiting ? { state: "review", when: recordMoment(cv.doc.attached_at, now) } : { state: "ready" },
    openCv,
    readCv,
    cvMoves: application.unprepared,
    startCv: application.prepare,
  };
}
