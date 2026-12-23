import { type FormEvent, type ReactNode, type RefObject, useEffect, useId, useRef, useState } from "react";
import { matchPath, useLocation } from "react-router-dom";
import { api, DEFAULT_FILTERS } from "../../api";
import {
  applicationsCaptureBoardEmpty,
  applicationsCaptureCancel,
  applicationsCaptureChange,
  applicationsCaptureComment,
  applicationsCaptureCommentAdd,
  applicationsCaptureCommentTitle,
  applicationsCaptureFailed,
  applicationsCaptureFind,
  applicationsCaptureFindFailed,
  applicationsCaptureFindHint,
  applicationsCaptureHintChoose,
  applicationsCaptureLoading,
  applicationsCaptureMatches,
  applicationsCaptureNoMatches,
  applicationsCaptureRoleFailed,
  applicationsCaptureRoleMeta,
  applicationsCaptureSave,
  applicationsCaptureSaveTitle,
  applicationsCaptureSaved,
  applicationsCaptureSavedAlready,
  applicationsCaptureStep,
  applicationsCaptureStepAdd,
  applicationsCaptureStepTitle,
  applicationsCommentPlaceholder,
  applicationsSearchPlaceholder,
  applicationsWsNextAdd,
} from "../../copy/gen/applications";
import { shellPaletteHintNavigate } from "../../copy/gen/shell";
import { STAGE_LABEL } from "../../copy/vocabulary";
import { useSaveCommand } from "../../context/useSaveCommand";
import { companyName } from "../../format";
import { type AsyncResource, useAsyncResource } from "../../hooks/useAsyncResource";
import { POSITION_ROUTE } from "../../routing/paths";
import {
  Button,
  CompanyIcon,
  Content,
  Dialog,
  DialogBody,
  DialogFoot,
  DialogHead,
  Kbd,
  Msg,
  PickList,
  pickListField,
  SEARCH_DEBOUNCE_MS,
  SearchField,
  useToast,
} from "../../ui";
import { ResourceLoadState } from "../../ui/ResourceLoadState";
import "../../design/materials/register-material.css";
import { COMMENT_MAX, DueChips, SAVE_KEYS_ARIA, SaveKeys, STEP_MAX, useSaveOnKeys, useWordsWrite } from "./CaptureParts";
import { GrowField } from "./GrowField";
import { stageName } from "./StageLabel";
import "./quickCapture.css";
import { draftGuard } from "./draftGuard";

/** What the command palette can capture without leaving the screen. */
export type CaptureKind = "step" | "comment" | "save";

/** A role the capture can be for: the posting's id, its name, whether it is
 *  saved, and where it stands in the pipeline (null for a Radar role). */
interface Role {
  job_id: number;
  title: string;
  company: string;
  starred: boolean;
  stage: string | null;
}

/** How many unsaved Radar roles a search for a role to save offers. */
const RADAR_SHOWN = 20;
/** Radar rows read per page while filling the matches with unsaved roles. */
const RADAR_PAGE = 50;

/** The role the page shows, when the palette was opened over one: a
 *  posting's address is the same whether it is a page or opened over a list. */
function roleUnder(pathname: string): number | null {
  const match = matchPath(POSITION_ROUTE, pathname) ?? matchPath("/job/:id", pathname);
  const id = Number(match?.params.id);
  return Number.isInteger(id) && id > 0 ? id : null;
}

/** When the role was last touched, for the order of the list: the newest on
 *  top, a role never touched last. */
const touched = (at: string | null) => (at ? Date.parse(at) : -Infinity);

function matches(role: Role, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || `${role.title} ${companyName(role.company)}`.toLowerCase().includes(q);
}

/** A role as the window names it: its mark, its title on a line of its own,
 *  and its company and stage under it. */
function RoleFace({ role }: { role: Role }) {
  const company = companyName(role.company);
  return (
    <>
      <CompanyIcon slug={role.company} display={company} size={28} />
      <span className="capture-face">
        <span className="capture-face-title"><Content text={role.title} /></span>
        <span className="capture-face-meta">
          {role.stage
            ? <Msg of={applicationsCaptureRoleMeta} args={{ stage: role.stage }} elems={{ company: <Content text={company} /> }} />
            : <Content text={company} />}
        </span>
      </span>
    </>
  );
}

/**
 * Adds a next step or a comment to a role, or saves a role, from wherever the
 * command palette was opened. A window on the standard (docs/ui.md,
 * "Windows") in two steps: which role, then the words. Over a role's posting
 * it opens on the words, for that role. Saving a role ends on the first step:
 * a role found on the Radar is saved as it is chosen.
 *
 * Every write goes through the role's save command, as the Workspace's own
 * do, so a board, a posting or an application page on screen behind the
 * dialog reads the role again. A step or a comment on a role that is not
 * saved yet saves it on the way, as it does from the posting.
 */
export function QuickCapture({ kind, onClose, onHeld }: {
  kind: CaptureKind;
  onClose: () => void;
  /** Told whether the window holds typed words or a save on its way, and false once it closes. */
  onHeld?: (held: boolean) => void;
}) {
  const { pathname } = useLocation();
  // The role under the palette when the window opened: a Back or a link
  // followed behind the window never moves the words onto another role.
  const [under] = useState(() => roleUnder(pathname));
  const opened = useAsyncResource<Role | null>(
    (signal) =>
      under == null
        ? Promise.resolve(null)
        : api.job(under, signal).then((job) => ({
          job_id: job.id,
          title: job.title,
          company: job.company,
          starred: job.is_favorite,
          stage: job.pipeline_stage ? STAGE_LABEL[job.pipeline_stage] : null,
        })),
    [under],
  );
  const [picked, setPicked] = useState<Role | null>(null);
  const [choosing, setChoosing] = useState(false);
  /** The role Change left, so the list opens with it highlighted. */
  const [left, setLeft] = useState<number | null>(null);
  const role = picked ?? (choosing ? null : opened.data);
  const [query, setQuery] = useState("");
  const [text, setText] = useState("");
  const [day, setDay] = useState("");
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const words = useRef<HTMLTextAreaElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const form = useRef<HTMLFormElement>(null);
  useSaveOnKeys(form);
  const roleId = role?.job_id;
  // The posting under the window is still being read, or could not be: no
  // role yet, and no list to choose one from.
  const reading = role == null && under != null && !choosing && (opened.loading || opened.error != null);
  // The list opens on its search. In this component's effect, not the list's
  // own: the overlay's effect runs between the two and notes the focused
  // element as the one to hand focus back to on close, which has to be what
  // opened the window.
  const listing = role == null && !reading;
  useEffect(() => {
    if (listing) search.current?.focus();
  }, [listing]);
  // Once the role is known, the words are what is left to give; words kept
  // from before a Change are taken up where they end.
  useEffect(() => {
    const field = words.current;
    if (roleId == null || !field) return;
    field.focus();
    field.setSelectionRange(field.value.length, field.value.length);
  }, [roleId]);
  // The pipeline is read once for the window, when the list is first asked
  // for, so going back to it with Change shows it at once. Over a posting it
  // is not read until then.
  const [listed, setListed] = useState(under == null);
  const board = useAsyncResource<Role[] | null>(
    (signal) =>
      kind === "save" || !listed
        ? Promise.resolve(null)
        : api.applications(signal).then((found) => [...found.applications]
          .sort((a, b) => touched(b.last_activity_at) - touched(a.last_activity_at))
          .map((card) => ({
            job_id: card.job_id, title: card.title, company: card.company, starred: card.starred, stage: stageName(card),
          }))),
    [kind, listed],
  );
  const writeWords = useWordsWrite();
  const saveRole = useSaveCommand();
  const { toast } = useToast();

  const title = kind === "step"
    ? applicationsCaptureStepTitle()
    : kind === "comment" ? applicationsCaptureCommentTitle() : applicationsCaptureSaveTitle();
  // Closing while a write is on its way would also let a later capture open,
  // and this write's landing would close that one.
  const changed = text.trim() !== "" || day !== "";
  const { dismiss, closeOnScrim } = draftGuard({ changed, saving, onClose });
  const held = changed || saving;
  useEffect(() => {
    onHeld?.(held);
  }, [onHeld, held]);
  useEffect(() => () => onHeld?.(false), [onHeld]);

  const save = async (target: Role) => {
    if (saving) return;
    setSaving(true);
    setFailed(false);
    try {
      if (kind === "save") {
        const { outcome } = await saveRole({
          jobId: target.job_id, was: false, next: true, show: () => undefined,
          send: () => api.setFavorite(target.job_id, true),
        });
        if (outcome !== "saved") throw new Error("The save did not land.");
        toast({ key: "capture", text: <Msg of={applicationsCaptureSaved} elems={{ title: <Content text={target.title} /> }} /> });
      } else {
        await writeWords(target, kind, text.trim(), day);
      }
      onClose();
    } catch {
      setFailed(true);
      setSaving(false);
    }
  };

  const savedAlready = kind === "save" && role?.starred === true;
  const ready = role != null && !savedAlready && (kind === "save" || text.trim() !== "") && !saving;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ready && role) void save(role);
  };
  const choose = () => {
    setLeft(role?.job_id ?? null);
    setListed(true);
    setPicked(null);
    setChoosing(true);
    setFailed(false);
  };
  const cancel = <Button variant="ghost" onClick={dismiss} disabled={saving}>{applicationsCaptureCancel()}</Button>;
  const failure = failed && <p className="ledger-form-error" role="alert">{applicationsCaptureFailed()}</p>;

  const frame = (body: ReactNode) => (
    <Dialog isOpen onClose={dismiss} label={title} size="medium" className="app-overlay capture" closeOnScrim={closeOnScrim}>
      {body}
    </Dialog>
  );

  if (reading) {
    // The posting under the dialog is read first; one that cannot be read is
    // said so, rather than a search offered as if there were no role here.
    return frame(
      <>
        <DialogHead><h2>{title}</h2></DialogHead>
        <DialogBody className="capture-body">
          {opened.error ? (
            <ResourceLoadState error={opened.error} failed={applicationsCaptureRoleFailed()} onRetry={opened.retry} />
          ) : (
            <ResourceLoadState error={null} loading={applicationsCaptureLoading()} />
          )}
        </DialogBody>
        <DialogFoot>
          {opened.error && <Button variant="link" className="is-leading" onClick={choose}>{applicationsCaptureChange()}</Button>}
          {cancel}
        </DialogFoot>
      </>,
    );
  }

  if (role == null) {
    return frame(
      <RoleStep
        kind={kind}
        field={search}
        board={board}
        chosen={left}
        title={title}
        query={query}
        onQuery={(next) => {
          setQuery(next);
          setFailed(false);
        }}
        saving={saving}
        failure={failure}
        cancel={cancel}
        onPick={(next) => {
          if (kind === "save") {
            void save(next);
            return;
          }
          setPicked(next);
          setChoosing(false);
          setFailed(false);
        }}
      />,
    );
  }

  return frame(
    <form className="ledger-form capture-form" onSubmit={submit} ref={form} noValidate>
      <DialogHead>
        <h2>{title}</h2>
        <div className="capture-role">
          <RoleFace role={role} />
          <Button variant="link" className="capture-change" disabled={saving} onClick={choose}>
            {applicationsCaptureChange()}
          </Button>
        </div>
      </DialogHead>
      {(kind !== "save" || savedAlready || failed) && (
        <DialogBody className="capture-body">
          {kind !== "save" && (
            <GrowField
              aria-label={kind === "step" ? applicationsCaptureStep() : applicationsCaptureComment()}
              placeholder={kind === "step" ? applicationsWsNextAdd() : applicationsCommentPlaceholder()}
              className="capture-words"
              data-kind={kind}
              rows={kind === "step" ? 2 : 4}
              lines={kind === "comment"}
              maxLength={kind === "step" ? STEP_MAX : COMMENT_MAX}
              value={text}
              onChange={(next) => {
                setText(next);
                setFailed(false);
              }}
              disabled={saving}
              fieldRef={words}
            />
          )}
          {kind === "step" && (
            <DueChips
              day={day}
              onDay={(next) => {
                setDay(next);
                setFailed(false);
              }}
              disabled={saving}
            />
          )}
          {savedAlready && <p className="capture-note" role="status">{applicationsCaptureSavedAlready()}</p>}
          {failure}
        </DialogBody>
      )}
      <DialogFoot>
        {cancel}
        <Button
          type="submit"
          variant="primary"
          disabled={!ready}
          aria-keyshortcuts={kind === "save" ? undefined : SAVE_KEYS_ARIA}
        >
          {kind === "step"
            ? applicationsCaptureStepAdd()
            : kind === "comment" ? applicationsCaptureCommentAdd() : applicationsCaptureSave()}
          {kind !== "save" && <SaveKeys />}
        </Button>
      </DialogFoot>
    </form>,
  );
}

/** The Radar's open roles matching `q` that are not saved yet, the first
 *  RADAR_SHOWN of them. Saved roles are left out after the read, so pages
 *  are read until enough are found or the matches run out. */
async function unsavedMatches(q: string, signal: AbortSignal): Promise<Role[]> {
  const found: Role[] = [];
  for (let offset = 0; found.length < RADAR_SHOWN; offset += RADAR_PAGE) {
    const page = await api.jobs({ ...DEFAULT_FILTERS, q, limit: RADAR_PAGE, offset }, signal);
    for (const job of page.items) {
      if (!job.is_favorite) found.push({ job_id: job.id, title: job.title, company: job.company, starred: false, stage: null });
    }
    if (page.items.length < RADAR_PAGE || offset + RADAR_PAGE >= page.total) break;
  }
  return found.slice(0, RADAR_SHOWN);
}

/** The first step: which role. A step or a comment is for a role in the
 *  pipeline, every one of them listed, the one touched last on top; a role
 *  to save is one of the Radar's open roles that is not saved yet, found by
 *  the Radar's own search. */
function RoleStep({ kind, field, board, chosen, title, query, onQuery, saving, failure, cancel, onPick }: {
  kind: CaptureKind;
  /** The search field, which the window focuses as the list opens. */
  field: RefObject<HTMLInputElement | null>;
  /** The pipeline's roles, the one touched last first; null to save a role. */
  board: AsyncResource<Role[] | null>;
  /** The role Change left, highlighted until the person moves or types. */
  chosen: number | null;
  title: string;
  query: string;
  onQuery: (query: string) => void;
  saving: boolean;
  failure: ReactNode;
  cancel: ReactNode;
  onPick: (role: Role) => void;
}) {
  const [asked, setAsked] = useState(query.trim());
  // The highlight follows a role, not a row number, so the role Change left
  // keeps it once the list arrives; none (or a role not listed) is the first.
  const [cursor, setCursor] = useState<number | null>(chosen);
  const listId = useId();

  useEffect(() => {
    const timer = window.setTimeout(() => setAsked(query.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  const radar = useAsyncResource<Role[] | null>(
    (signal) =>
      kind !== "save" || !asked
        ? Promise.resolve(null)
        : unsavedMatches(asked, signal),
    [kind, asked],
  );

  const found = kind === "save" ? radar.data : board.data?.filter((role) => matches(role, query)) ?? null;
  const loading = kind === "save" ? radar.loading : board.loading;
  const readFailed = kind === "save" ? radar.error : board.error;
  const waiting = kind === "save" && !asked;
  const items = found ?? [];
  // Choosing a Radar role saves it at once, so a result is chosen only once
  // it answers what is typed now: the previous text's results stay on screen
  // through the debounce and the read, and Enter or a click there does nothing.
  const current = kind !== "save" || (asked === query.trim() && !radar.loading);
  const at = Math.max(0, items.findIndex((role) => role.job_id === cursor));
  const list = {
    id: listId,
    items,
    keyOf: (role: Role) => role.job_id,
    active: at,
    onActive: (index: number) => setCursor(items[index]?.job_id ?? null),
    onPick: (role: Role) => {
      if (!saving && current) onPick(role);
    },
  };

  return (
    <>
      <DialogHead>
        <h2>{title}</h2>
        <SearchField
          ref={field}
          label={applicationsCaptureFind()}
          placeholder={applicationsSearchPlaceholder()}
          value={query}
          onChange={(next) => {
            onQuery(next);
            setCursor(null);
          }}
          autoComplete="off"
          {...pickListField(list)}
        />
      </DialogHead>
      <DialogBody className="capture-body capture-pick">
        {readFailed ? (
          <ResourceLoadState
            error={readFailed}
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
          <PickList {...list} label={applicationsCaptureMatches()}>
            {(role) => <RoleFace role={role} />}
          </PickList>
        )}
        {failure}
      </DialogBody>
      <DialogFoot>
        <span className="capture-keys is-leading" aria-hidden="true">
          <span><Kbd>↑</Kbd><Kbd>↓</Kbd> {shellPaletteHintNavigate()}</span>
          <span><Kbd>↵</Kbd> {applicationsCaptureHintChoose()}</span>
        </span>
        {cancel}
      </DialogFoot>
    </>
  );
}
