import { useCallback, useEffect, useMemo, useRef } from "react";
import { api, isNotFound, type ApplicationCard, type ApplicationDetail, type Job } from "../../api";
import { useJobWorkspace } from "../../context/JobWorkspace";
import { useSaveCommand } from "../../context/useSaveCommand";
import type { StageSlug } from "../../copy/vocabulary";
import { useAsyncResource, useRefetchOn, type AsyncResource } from "../../hooks/useAsyncResource";
import { holdRead } from "../../hooks/useRoleSaves";
import { useVisibleInterval } from "../../hooks/useVisibleInterval";
import { useToast } from "../../ui";
import {
  applicationsMoveUndo,
  applicationsRemoveFailed,
  applicationsRemoved,
  applicationsUndoFailed,
} from "../../copy/gen/applications";
import { boardStage, movedCard } from "./board";
import { useRoleWrite, type PostingPursuit, type RoleWrite } from "./useRoleWrite";
import { useStageMove, type PursuitWrite } from "./useStageMove";

/** Whether the board shows the role, from what the posting knows: starred, or
 *  pursued past Considering. A role pursued in Considering without its star is
 *  not on the board, and so not in the pipeline here either. A list row has no
 *  pursuit, only the stage the server names for a role on the board. */
function onBoardByPosting(job: Pick<Job, "is_favorite" | "pursuit" | "pipeline_stage">): boolean {
  if (job.pursuit === undefined) return job.is_favorite || job.pipeline_stage != null;
  return job.is_favorite || (job.pursuit != null && job.pursuit.stage !== "saved");
}

/** The card the board would draw, built from the posting while the
 *  application itself is still on its way. */
function provisionalCard(job: Job): ApplicationCard {
  const pursuit = job.pursuit;
  return {
    job_id: job.id,
    pursuit_id: pursuit?.id ?? null,
    stage: pursuit?.stage ?? job.pipeline_stage ?? "saved",
    priority: pursuit?.priority ?? 3,
    // The posting's read does not say whether one was chosen; the board's
    // read, which replaces this card, does.
    priority_set: false,
    starred: job.is_favorite,
    company: job.company,
    title: job.title,
    level_band: job.level_band,
    posting_status: job.status,
    pay_currency: job.disclosed_comp?.disclosed ? job.disclosed_comp.currency : null,
    company_unfollowed: job.company_unfollowed ?? false,
    // The posting's read says that the role moved, not where to; the board's
    // read, which replaces this card, does.
    moved_to: null,
    next_action: pursuit?.next_action ?? null,
    next_action_due: pursuit?.next_action_due ?? null,
    // The posting's read names the soonest step only; the application's read
    // that replaces this card lists them all.
    steps: [],
    cv_to_review: null,
    next_interview: null,
    unscheduled_round: null,
    awaiting_outcome: null,
    comment_count: 0,
    stage_since: null,
    last_activity_at: null,
    last_contact_at: null,
    ended_at_stage: null,
  };
}

/** How often the open role is read again for what the person's assistant put on it. */
const ROLE_POLL_MS = 15_000;

export interface PostingApplication {
  /** The board shows the role. */
  onBoard: boolean;
  /** The application as the board draws it; null when the role is not on it. */
  card: ApplicationCard | null;
  /** The application's history: its stages in the order reached and its
   *  interviews. Empty until the application has loaded. */
  history: Pick<ApplicationDetail, "stages_reached" | "interviews">;
  /** A stage move, the pipeline's own: it paints, writes, offers Undo. */
  move: ReturnType<typeof useStageMove>;
  /** Takes the role out of the pipeline at any stage, with Undo. */
  remove: () => void;
  /** Starting to prepare the role would move it to Researching: it is in
   *  Considering, or not in the pipeline. */
  unprepared: boolean;
  /** Starts preparing the role: one still in Considering, or outside the
   *  pipeline, moves to Researching, and Undo puts it back where it was. A
   *  role further on stays where it is. */
  prepare: () => void;
  /** The application as read, once it has loaded; null before and off the board. */
  detail: ApplicationDetail | null;
  /** The read of `detail`, for a screen that says it is loading or failed and
   *  offers Try again. A failed read again after a write is not an error
   *  here: the application last read stays. */
  load: Pick<AsyncResource<ApplicationDetail>, "data" | "error" | "loading" | "retry">;
  /** Paints the application read here, ahead of the write that changes it. */
  paintDetail: (change: (current: ApplicationDetail) => ApplicationDetail) => void;
  /** Reads the application again. */
  reread: () => Promise<unknown>;
  /** The role is on the board and its application could not be read yet, so
   *  what it holds is not known. */
  unread: boolean;
  /** Why the last read of an unread role failed; null while one is on its way. */
  readFailed: Error | null;
  /** Reads the application again if the role is still the one open: what a
   *  change made on an earlier role asks for once it has failed. */
  rereadRole: (jobId: number) => Promise<unknown>;
  /** The pursuit write, through the save command. */
  write: PursuitWrite;
  /** Any other write to the role's pursuit (a next step), through the save
   *  command, so every reader of the role follows. */
  writeRole: RoleWrite;
}

/**
 * The posting's view of its application: the same application the pipeline
 * reads (`GET /api/applications/{id}`), so its stage, how long it has been
 * there, the dates each stage was reached and the next interview are the
 * board's. Read only while the role is on the board.
 *
 * Every write goes through the save command, so the board and an application
 * page this posting covers re-read it, and so does this: the application's
 * read has this one owner, the announcement of a write that landed. The posting's own star and pursuit are
 * kept in step through `showSaved` and `paintPosting`: the card falls back to
 * them while the application loads, and after it leaves the board. A role
 * starred alone has no pursuit until its first pursuit write, whose answer
 * `startPursuit` hands to the posting.
 */
export function usePostingApplication(
  job: Job | null,
  { showSaved, paintPosting, startPursuit, rereadPosting }: {
    showSaved: (on: boolean) => void;
    paintPosting: (stage: StageSlug) => void;
    /** Gives the posting the pursuit a write left, when it has none of its own. */
    startPursuit?: (pursuit: PostingPursuit) => void;
    /** Reads the posting again, its stage and star as the server holds them. */
    rereadPosting: () => void;
  },
): PostingApplication {
  const { favVersion } = useJobWorkspace();
  const saveRole = useSaveCommand();
  const { toast } = useToast();
  const jobId = job?.id ?? null;
  // A write made on one role can settle after another is open: what it paints
  // and reads then is the role it was made on, or nothing.
  const openJob = useRef(jobId);
  openJob.current = jobId;
  const wanted = job != null && onBoardByPosting(job);

  const detail = useAsyncResource<ApplicationDetail | null>(
    (signal) =>
      jobId == null || !wanted
        ? Promise.resolve(null)
        : api.application(jobId, signal).catch((error: unknown) => {
          if (isNotFound(error)) return null;
          throw error;
        }),
    [jobId, wanted],
    // A read answered while a newer write to the role is in flight may list
    // what that write changes as it was: the role's last write reads again.
    { hold: () => jobId != null && holdRead(jobId) },
  );
  const { mutate, refresh } = detail;
  const reread = useCallback(() => refresh({ preserveData: true }), [refresh]);
  const rereadRole = useCallback(
    (target: number) => (openJob.current === target ? reread() : Promise.resolve()),
    [reread],
  );
  // A star or a stage set on any other surface changes the application.
  useRefetchOn(favVersion, reread);
  // Nothing here announces what the person's assistant writes, such as the CV
  // it was asked for: the role reads again while it is on screen, and at once
  // when the person comes back to it. The first read is left to finish: one
  // that took its place and failed would leave nothing on screen to say so.
  const reading = useRef(true);
  reading.current = detail.loading && !detail.data;
  const poll = useCallback(() => {
    if (!reading.current) void reread();
  }, [reread]);
  useVisibleInterval(poll, ROLE_POLL_MS, { enabled: wanted, leading: false });

  const loaded = detail.data && detail.data.application.job_id === jobId ? detail.data : null;
  // Read before, and gone now: the role left the pipeline in another window or
  // through the person's assistant, and the posting still draws it as in it. A
  // role this page took out is forgotten: as its Undo puts it back, it reads as
  // gone until that write lands.
  const had = useRef<number | null>(null);
  const left = wanted && !loaded && !detail.loading && !detail.error;
  useEffect(() => {
    if (!wanted) had.current = null;
    else if (loaded) had.current = jobId;
    else if (left && had.current === jobId) {
      had.current = null;
      rereadPosting();
    }
  }, [wanted, loaded, left, jobId, rereadPosting]);
  const card = useMemo(() => {
    if (!job) return null;
    const base = loaded?.application ?? provisionalCard(job);
    // The star is the posting's: it paints first, the application follows.
    return { ...base, starred: job.is_favorite };
  }, [job, loaded]);
  const onBoard = card != null && (card.starred || card.stage !== "saved");

  const paint = useCallback(
    (target: number, stage: StageSlug) => {
      if (openJob.current !== target) return;
      const now = new Date().toISOString();
      mutate((current) => current && {
        ...current,
        application: movedCard(current.application, stage, now),
      });
      paintPosting(stage);
    },
    [mutate, paintPosting],
  );

  const show = useCallback(
    (target: number, saved: boolean) => {
      if (openJob.current === target) showSaved(saved);
    },
    [showSaved],
  );
  // The posting painted the stage it asked for, and whether the role is on the
  // board follows that stage: a failed write reads back the one the server
  // kept, or a role left unstarred would drop off the posting. The role reads
  // again too: a refusal such as a CV already held or sent means the page's
  // copy of it is behind, and every retry would meet the same refusal.
  const failed = useCallback(
    (target: number) => {
      if (openJob.current !== target) return;
      rereadPosting();
      void reread();
    },
    [rereadPosting, reread],
  );
  const { writeRole, write } = useRoleWrite({ show, failed, wrote: startPursuit });
  const move = useStageMove({ paint, refresh: reread, write });

  // The role whose start is on its way. A role that was outside the pipeline
  // has no stage to paint until it is read again: a second start in between
  // would move it as a role in Considering, whose Undo leaves it saved.
  const starting = useRef<number | null>(null);
  const title = card?.title ?? "";
  const stage = card?.stage ?? "saved";
  const remove = useCallback(() => {
    if (jobId == null) return;
    // A start that still reads the role gives way: it would bring it back.
    starting.current = null;
    const left = stage;
    const starred = card?.starred ?? false;
    // Out of the pipeline a role is at Considering with no star, so the
    // posting paints both. A failed removal puts back the star the role had,
    // which a role past Considering may not; Undo puts back a star always.
    const place = (on: boolean, star = on) => {
      if (openJob.current !== jobId) return;
      paintPosting(on ? left : "saved");
      showSaved(star);
    };
    saveRole({
      jobId, was: true, next: false, show: (on) => place(on, on && starred), send: () => api.setFavorite(jobId, false),
    })
      .then(({ outcome }) => {
        if (outcome !== "saved") return;
        toast({
          key: "job",
          text: applicationsRemoved({ title }),
          action: {
            label: applicationsMoveUndo(),
            onClick: () => {
              saveRole({ jobId, was: false, next: true, show: place, send: () => api.setFavorite(jobId, true, { restore: true }) })
                .catch(() => toast({ key: "job", tone: "error", text: applicationsUndoFailed({ title }) }));
            },
          },
        });
      })
      .catch(() => toast({ key: "job", tone: "error", text: applicationsRemoveFailed({ title }) }));
  }, [card?.starred, jobId, paintPosting, saveRole, showSaved, stage, toast, title]);

  const place = useCallback((target: number, on: boolean, at: StageSlug) => {
    if (openJob.current !== target) return;
    paintPosting(on ? at : "saved");
    showSaved(on);
  }, [paintPosting, showSaved]);
  const unprepared = job != null && (!onBoard || stage === "saved");
  const movedOn = useRef(!unprepared);
  movedOn.current = !unprepared;
  useEffect(() => {
    if (!unprepared) starting.current = null;
  }, [unprepared]);
  useEffect(() => () => { starting.current = null; }, [jobId]);
  const prepare = useCallback(() => {
    if (!job || !unprepared || starting.current === job.id) return;
    const over = () => {
      if (starting.current === job.id) starting.current = null;
    };
    starting.current = job.id;
    const start = async (): Promise<boolean> => {
      // The person took the sentence, they did not pick a stage: a role moved
      // on from another window since this page read it stays where it is. A
      // role that cannot be read starts from what the page shows.
      const now = await api.application(job.id).then(
        (read) => read.application,
        (error: unknown) => (isNotFound(error) ? null : undefined),
      );
      if (now && boardStage(now.stage) !== "saved") {
        failed(job.id);
        return false;
      }
      // Moved on or taken out from this page while the read was on its way: the
      // read may be older than that.
      if (openJob.current === job.id && (movedOn.current || starting.current !== job.id)) return false;
      const listed = now === undefined ? (onBoard ? card : null) : now;
      if (listed && (listed.starred || listed.stage !== "saved")) return move(listed, "researching");
      // Outside the pipeline the move saves the role too, so Undo takes it out
      // again: moved back alone, it would stay as a role the person never saved.
      return move({ ...provisionalCard(job), stage: "saved", starred: false }, "researching", undefined, () => {
        over();
        return saveRole({
          jobId: job.id, was: true, next: false,
          show: (on) => place(job.id, on, "researching"),
          send: () => api.setFavorite(job.id, false),
        });
      });
    };
    void start().then((moved) => { if (!moved) over(); });
  }, [card, failed, job, move, onBoard, place, saveRole, unprepared]);

  const unread = onBoard && wanted && !loaded
    && (detail.loading || detail.refreshing || detail.error != null || detail.refreshError != null);
  const readFailed = unread && !detail.refreshing ? detail.refreshError ?? detail.error : null;

  const history = useMemo(
    () => ({ stages_reached: loaded?.stages_reached ?? [], interviews: loaded?.interviews ?? [] }),
    [loaded],
  );

  const paintDetail = useCallback(
    (change: (current: ApplicationDetail) => ApplicationDetail) => mutate((current) => current && change(current)),
    [mutate],
  );

  return {
    onBoard,
    card: onBoard ? card : null,
    history,
    move,
    remove,
    unprepared,
    prepare,
    detail: onBoard ? loaded : null,
    load: { data: onBoard ? loaded : null, error: detail.error, loading: detail.loading, retry: detail.retry },
    paintDetail,
    reread,
    unread,
    readFailed,
    rereadRole,
    write,
    writeRole,
  };
}
