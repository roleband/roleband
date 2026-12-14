import { type FormEvent, useEffect, useId, useMemo, useRef, useState } from "react";
import { matchPath, useLocation } from "react-router-dom";
import { api, DEFAULT_FILTERS } from "../../api";
import {
  applicationsCaptureCancel,
  applicationsCaptureBoardEmpty,
  applicationsCaptureChange,
  applicationsCaptureComment,
  applicationsCaptureCommentAdd,
  applicationsCaptureCommentAdded,
  applicationsCaptureCommentTitle,
  applicationsCaptureDue,
  applicationsCaptureFailed,
  applicationsCaptureFind,
  applicationsCaptureFindFailed,
  applicationsCaptureFindHint,
  applicationsCaptureFor,
  applicationsCaptureRoleFailed,
  applicationsCaptureLoading,
  applicationsCaptureMatches,
  applicationsCaptureNoMatches,
  applicationsCaptureSave,
  applicationsCaptureSaveTitle,
  applicationsCaptureSaved,
  applicationsCaptureSavedAlready,
  applicationsCaptureStep,
  applicationsCaptureStepAdd,
  applicationsCaptureStepAdded,
  applicationsCaptureStepTitle,
} from "../../copy/gen/applications";
import { useSaveCommand } from "../../context/useSaveCommand";
import { companyName } from "../../format";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { POSITION_ROUTE } from "../../routing/paths";
import { Button, Content, Dialog, Msg, SEARCH_DEBOUNCE_MS, useToast } from "../../ui";
import { ResourceLoadState } from "../../ui/ResourceLoadState";
import "../../design/materials/register-material.css";
import { dueFromDay } from "./monthGrid";
import { useRoleWrite } from "./useRoleWrite";
import "./quickCapture.css";

/** What the command palette can capture without leaving the screen. */
export type CaptureKind = "step" | "comment" | "save";

/** A role the capture can be for: the posting's id, its name, and whether it
 *  is already saved. */
interface Role {
  job_id: number;
  title: string;
  company: string;
  starred: boolean;
}

const SHOWN = 8;
/** Radar rows read per page while filling the matches with unsaved roles. */
const RADAR_PAGE = 50;
/** The server's longest step and comment (`StepWrite`, `CommentWrite`). */
const STEP_MAX = 2_000;
const COMMENT_MAX = 20_000;

/** The role the page shows, when the palette was opened over one: a
 *  posting's address is the same whether it is a page or opened over a list. */
function roleUnder(pathname: string): number | null {
  const match = matchPath(POSITION_ROUTE, pathname) ?? matchPath("/job/:id", pathname);
  const id = Number(match?.params.id);
  return Number.isInteger(id) && id > 0 ? id : null;
}

function matches(role: Role, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || `${role.title} ${companyName(role.company)}`.toLowerCase().includes(q);
}

/**
 * Adds a next step or a comment to a role, or saves a role, from wherever the
 * command palette was opened. Over a role's posting it is for that role;
 * anywhere else the person picks one: a step or a comment goes on a role in
 * the pipeline, and a role to save is found among the Radar's.
 *
 * Every write goes through the role's save command, as the Workspace's own
 * do, so a board, a posting or an application page on screen behind the
 * dialog reads the role again. A step or a comment on a role that is not
 * saved yet saves it on the way, as it does from the posting.
 */
export function QuickCapture({ kind, onClose }: { kind: CaptureKind; onClose: () => void }) {
  const { pathname } = useLocation();
  const under = useMemo(() => roleUnder(pathname), [pathname]);
  const opened = useAsyncResource<Role | null>(
    (signal) =>
      under == null
        ? Promise.resolve(null)
        : api.job(under, signal).then((job) => ({
          job_id: job.id, title: job.title, company: job.company, starred: job.is_favorite,
        })),
    [under],
  );
  const [picked, setPicked] = useState<Role | null>(null);
  const [choosing, setChoosing] = useState(false);
  const role = picked ?? (choosing ? null : opened.data);
  const [text, setText] = useState("");
  const [day, setDay] = useState("");
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  // Once the role is known, the words are what is left to give.
  const words = useRef<HTMLTextAreaElement>(null);
  const roleId = role?.job_id;
  useEffect(() => {
    if (roleId != null) words.current?.focus();
  }, [roleId]);
  const { writeRole } = useRoleWrite();
  const saveRole = useSaveCommand();
  const { toast } = useToast();
  const textId = useId();
  const dueId = useId();

  const title = kind === "step"
    ? applicationsCaptureStepTitle()
    : kind === "comment" ? applicationsCaptureCommentTitle() : applicationsCaptureSaveTitle();
  const savedAlready = kind === "save" && role?.starred === true;
  const ready = role != null && !savedAlready && (kind === "save" || text.trim() !== "") && !saving;
  // A write on its way is the draft's only copy until it lands, so the dialog
  // stays until then: closing it would let a later capture open, and this
  // write's landing would close that one.
  const dismiss = () => {
    if (!saving) onClose();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || role == null) return;
    setSaving(true);
    setFailed(false);
    const name = { title: <Content text={role.title} /> };
    try {
      if (kind === "save") {
        const { outcome } = await saveRole({
          jobId: role.job_id, was: false, next: true, show: () => undefined,
          send: () => api.setFavorite(role.job_id, true),
        });
        if (outcome !== "saved") throw new Error("The save did not land.");
        toast({ key: "capture", text: <Msg of={applicationsCaptureSaved} elems={name} /> });
      } else {
        const words = text.trim();
        await writeRole(
          role,
          kind === "step"
            ? () => api.addStep(role.job_id, { text: words, due: day ? dueFromDay(day) : null })
            : () => api.addComment(role.job_id, words),
        );
        toast({
          key: "capture",
          text: <Msg of={kind === "step" ? applicationsCaptureStepAdded : applicationsCaptureCommentAdded} elems={name} />,
        });
      }
      onClose();
    } catch {
      setFailed(true);
      setSaving(false);
    }
  };

  return (
    <Dialog isOpen onClose={dismiss} label={title} width={520} className="app-overlay capture">
      <form className="ledger-form capture-form" onSubmit={(event) => void submit(event)} noValidate>
        <h2 className="capture-title">{title}</h2>
        {role ? (
          <p className="capture-role">
            <span>
              <Msg
                of={applicationsCaptureFor}
                elems={{ title: <Content text={role.title} />, company: <Content text={companyName(role.company)} /> }}
              />
            </span>
            <Button
              variant="link"
              disabled={saving}
              onClick={() => {
                setPicked(null);
                setChoosing(true);
                setFailed(false);
              }}
            >
              {applicationsCaptureChange()}
            </Button>
          </p>
        ) : under != null && opened.loading && !choosing ? (
          <ResourceLoadState error={null} loading={applicationsCaptureLoading()} />
        ) : under != null && opened.error && !choosing ? (
          // The posting under the dialog could not be read: say so, rather
          // than offer a search as if there were no role here.
          <div className="capture-role-failed">
            <ResourceLoadState error={opened.error} failed={applicationsCaptureRoleFailed()} onRetry={opened.retry} />
            <Button variant="link" onClick={() => setChoosing(true)}>{applicationsCaptureChange()}</Button>
          </div>
        ) : (
          <RolePicker
            kind={kind}
            onPick={(next) => {
              setPicked(next);
              setChoosing(false);
              setFailed(false);
            }}
          />
        )}
        {savedAlready && <p className="capture-note" role="status">{applicationsCaptureSavedAlready()}</p>}
        {kind !== "save" && (
          <div>
            <label htmlFor={textId}>{kind === "step" ? applicationsCaptureStep() : applicationsCaptureComment()}</label>
            <textarea
              id={textId}
              rows={kind === "step" ? 2 : 4}
              maxLength={kind === "step" ? STEP_MAX : COMMENT_MAX}
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                setFailed(false);
              }}
              disabled={saving}
              ref={words}
            />
          </div>
        )}
        {kind === "step" && (
          <div>
            <label htmlFor={dueId}>{applicationsCaptureDue()}</label>
            <input
              id={dueId}
              type="date"
              value={day}
              onChange={(event) => {
                setDay(event.target.value);
                setFailed(false);
              }}
              disabled={saving}
            />
          </div>
        )}
        {failed && <p className="ledger-form-error" role="alert">{applicationsCaptureFailed()}</p>}
        <div className="ledger-form-actions">
          <Button variant="ghost" onClick={dismiss} disabled={saving}>{applicationsCaptureCancel()}</Button>
          <Button type="submit" variant="primary" disabled={!ready}>
            {kind === "step"
              ? applicationsCaptureStepAdd()
              : kind === "comment" ? applicationsCaptureCommentAdd() : applicationsCaptureSave()}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** The Radar's open roles matching `q` that are not saved yet, the first
 *  SHOWN of them. Saved roles are left out after the read, so pages are read
 *  until SHOWN are found or the matches run out. */
async function unsavedMatches(q: string, signal: AbortSignal): Promise<Role[]> {
  const found: Role[] = [];
  for (let offset = 0; found.length < SHOWN; offset += RADAR_PAGE) {
    const page = await api.jobs({ ...DEFAULT_FILTERS, q, limit: RADAR_PAGE, offset }, signal);
    for (const job of page.items) {
      if (!job.is_favorite) found.push({ job_id: job.id, title: job.title, company: job.company, starred: false });
    }
    if (page.items.length < RADAR_PAGE || offset + RADAR_PAGE >= page.total) break;
  }
  return found.slice(0, SHOWN);
}

/** Finds the role to capture for. A step or a comment is for a role in the
 *  pipeline, so it searches the board; a role to save is one of the Radar's
 *  open roles that is not saved yet, found by the Radar's own search. */
function RolePicker({ kind, onPick }: { kind: CaptureKind; onPick: (role: Role) => void }) {
  const [query, setQuery] = useState("");
  const [asked, setAsked] = useState("");
  const findId = useId();
  const listId = useId();
  const field = useRef<HTMLInputElement>(null);

  useEffect(() => field.current?.focus(), []);
  useEffect(() => {
    const timer = window.setTimeout(() => setAsked(query.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  const board = useAsyncResource<Role[] | null>(
    (signal) =>
      kind === "save"
        ? Promise.resolve(null)
        : api.applications(signal).then((found) => found.applications.map((card) => ({
          job_id: card.job_id, title: card.title, company: card.company, starred: card.starred,
        }))),
    [kind],
  );
  const radar = useAsyncResource<Role[] | null>(
    (signal) =>
      kind !== "save" || !asked
        ? Promise.resolve(null)
        : unsavedMatches(asked, signal),
    [kind, asked],
  );

  const found = kind === "save" ? radar.data : board.data?.filter((role) => matches(role, query)).slice(0, SHOWN);
  const loading = kind === "save" ? radar.loading : board.loading;
  const failed = kind === "save" ? radar.error : board.error;
  const waiting = kind === "save" && !asked;

  return (
    <div className="capture-picker">
      <label htmlFor={findId}>{applicationsCaptureFind()}</label>
      <input
        ref={field}
        id={findId}
        type="search"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        aria-controls={listId}
        autoComplete="off"
      />
      {failed ? (
        <ResourceLoadState
          error={failed}
          failed={applicationsCaptureFindFailed()}
          onRetry={kind === "save" ? radar.retry : board.retry}
        />
      ) : waiting ? (
        <p className="capture-note">{applicationsCaptureFindHint()}</p>
      ) : loading && !found ? (
        <ResourceLoadState error={null} loading={applicationsCaptureLoading()} />
      ) : found && found.length === 0 ? (
        <p className="capture-note" role="status">
          {kind !== "save" && board.data?.length === 0 ? applicationsCaptureBoardEmpty() : applicationsCaptureNoMatches()}
        </p>
      ) : (
        <ul id={listId} className="capture-matches" aria-label={applicationsCaptureMatches()}>
          {found?.map((role) => (
            <li key={role.job_id}>
              <Button variant="ghost" className="capture-match" onClick={() => onPick(role)}>
                <span className="capture-match-title"><Content text={role.title} /></span>
                <span className="capture-match-company"><Content text={companyName(role.company)} /></span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
