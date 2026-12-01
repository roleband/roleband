/* Applications: the pipeline board, one application, its activity, and the
   comment, interview and next-step writes on it. One domain of the typed
   client; `index.ts` composes `api`. A stage move, a priority and the notes
   are `setPursuit` in `profile.ts`, the route every surface writes a pursuit
   through. */

import type { Schemas } from "./schemas";
import { localFetch } from "./localAuthentication";
import { deleteJSON, getJSON, httpError, patchJSON, postJSON, putJSON, unanswered } from "./transport";

/** A file the API serves, as its bytes and the type it was served with. Only
 *  the CV reader reads one, so it lives here, out of the app's first load. */
async function getBlob(url: string, signal?: AbortSignal): Promise<Blob> {
  let res: Response;
  try {
    res = await (signal ? localFetch(url, { signal }) : localFetch(url));
  } catch (caught) {
    throw unanswered(caught);
  }
  if (!res.ok) throw await httpError(res);
  return res.blob();
}

/** One application as the board shows it. A starred role with no pursuit yet
 *  is a card at `saved` with `pursuit_id` null. */
export type ApplicationCard = Schemas["ApplicationCard"];

/** A round a card names: its next one, or the one waiting for its outcome. */
export type ApplicationCardInterview = Schemas["ApplicationCardInterview"];

export type ApplicationBoard = Schemas["ApplicationBoardResponse"];

/** One application: its card, every interview, and when it reached each stage. */
export type ApplicationDetail = Schemas["ApplicationDetailResponse"];

export type ApplicationInterview = Schemas["ApplicationInterview"];

/** One entry of an application's feed: a comment or a recorded change. */
export type ActivityItem = Schemas["ApplicationActivityResponse"]["items"][number];

/** The notes as one writing session left them. */
export type NotesVersion = Schemas["NotesVersion"];

/** An interview as a write sends it. */
export type InterviewWrite = Schemas["InterviewWrite"];

/** A partial interview write: an absent field is left as it is. */
export type InterviewUpdate = Schemas["InterviewUpdate"];

/** One next step the person owes; open while `done_at` is null. */
export type ApplicationStep = Schemas["ApplicationStep"];

/** A next step as a write adds it. */
export type StepWrite = Schemas["StepWrite"];

/** A partial step write: an absent field is left as it is; `done` ticks it or opens it again. */
export type StepUpdate = Schemas["StepUpdate"];

/** The CV the person keeps with a role; the file itself is `cvFile`. */
export type ApplicationCv = Schemas["ApplicationCv"];

/** One interview or dated next step on the calendar, naming its application by job id. */
export type ApplicationCalendarItem = Schemas["ApplicationCalendarResponse"]["items"][number];

export const applicationsApi = {
  applications: (signal?: AbortSignal) => getJSON<ApplicationBoard>("/api/applications", signal),
  application: (jobId: number, signal?: AbortSignal) =>
    getJSON<ApplicationDetail>(`/api/applications/${jobId}`, signal),
  /** Every interview and dated next step from `start` up to `end`, six weeks at most. */
  calendar: (start: Date, end: Date, signal?: AbortSignal) =>
    getJSON<Schemas["ApplicationCalendarResponse"]>(
      `/api/applications/calendar?${new URLSearchParams({ start: start.toISOString(), end: end.toISOString() })}`,
      signal,
    ),
  activity: (jobId: number, signal?: AbortSignal) =>
    getJSON<Schemas["ApplicationActivityResponse"]>(`/api/applications/${jobId}/activity`, signal),
  notesVersions: (jobId: number) =>
    getJSON<Schemas["NotesVersionsResponse"]>(`/api/applications/${jobId}/notes/versions`),
  addComment: (jobId: number, body: string) =>
    postJSON<Schemas["ApplicationCommentResponse"]>(`/api/jobs/${jobId}/pursuit/comments`, { body }),
  editComment: (jobId: number, commentId: number, body: string) =>
    putJSON<Schemas["ApplicationCommentResponse"]>(`/api/jobs/${jobId}/pursuit/comments/${commentId}`, { body }),
  deleteComment: (jobId: number, commentId: number) =>
    deleteJSON<Schemas["ApplicationDeleted"]>(`/api/jobs/${jobId}/pursuit/comments/${commentId}`),
  addInterview: (jobId: number, interview: InterviewWrite) =>
    postJSON<Schemas["ApplicationInterviewResponse"]>(`/api/jobs/${jobId}/pursuit/interviews`, interview),
  updateInterview: (jobId: number, interviewId: number, update: InterviewUpdate) =>
    patchJSON<Schemas["ApplicationInterviewResponse"]>(
      `/api/jobs/${jobId}/pursuit/interviews/${interviewId}`, update,
    ),
  deleteInterview: (jobId: number, interviewId: number) =>
    deleteJSON<Schemas["ApplicationDeleted"]>(`/api/jobs/${jobId}/pursuit/interviews/${interviewId}`),
  addStep: (jobId: number, step: StepWrite) =>
    postJSON<Schemas["ApplicationStepResponse"]>(`/api/jobs/${jobId}/pursuit/steps`, step),
  updateStep: (jobId: number, stepId: number, update: StepUpdate) =>
    patchJSON<Schemas["ApplicationStepResponse"]>(`/api/jobs/${jobId}/pursuit/steps/${stepId}`, update),
  deleteStep: (jobId: number, stepId: number) =>
    deleteJSON<Schemas["ApplicationDeleted"]>(`/api/jobs/${jobId}/pursuit/steps/${stepId}`),
  /** Keeps a CV the person made with the role; the bytes go as base64, the
   *  API taking JSON only. */
  attachCv: (jobId: number, cv: Schemas["CvWrite"]) =>
    postJSON<Schemas["ApplicationCvResponse"]>(`/api/jobs/${jobId}/pursuit/cv`, cv),
  cvFile: (jobId: number, cvId: number, signal?: AbortSignal) =>
    getBlob(`/api/jobs/${jobId}/pursuit/cv/${cvId}`, signal),
  markCvSent: (jobId: number, cvId: number, sent: boolean) =>
    patchJSON<Schemas["ApplicationCvResponse"]>(`/api/jobs/${jobId}/pursuit/cv/${cvId}`, { sent } satisfies Schemas["CvSentWrite"]),
  discardCv: (jobId: number, cvId: number) =>
    deleteJSON<Schemas["ApplicationDeleted"]>(`/api/jobs/${jobId}/pursuit/cv/${cvId}`),
};
