// Card: What you told your assistant. Each thing the person said about
// themselves while an assistant helped them, kept once for every role. Here
// they read it, correct it, pin what matters for every role, give back what an
// assistant was asked to forget, and delete any of it for good, which no
// assistant can. So the card is drawn whenever something is kept, with or
// without Top picks.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, type ToldEverything, type ToldItem } from "../../api";
import { errorText } from "../../api/errorText";
import { ApiError } from "../../api/transport";
import { date } from "../../copy/format";
import {
  aiAimLineCancel,
  aiAimLineSave,
  aiToldCardBy,
  aiToldCardCorrect,
  aiToldCardDelete,
  aiToldCardDeleteAll,
  aiToldCardDeleteAllNote,
  aiToldCardDeleteAllTitle,
  aiToldCardDeleteFailed,
  aiToldCardDeleteNote,
  aiToldCardDeleteTitle,
  aiToldCardDeleted,
  aiToldCardEarlier,
  aiToldCardField,
  aiToldCardForgotten,
  aiToldCardIntro,
  aiToldCardLoadFailed,
  aiToldCardOrEarlier,
  aiToldCardPin,
  aiToldCardPinned,
  aiToldCardRestore,
  aiToldCardRole,
  aiToldCardSaveFailed,
  aiToldCardShowAll,
  aiToldCardShowFewer,
  aiToldCardTitle,
  aiToldCardTooLong,
  aiToldCardUnpin,
} from "../../copy/gen/ai";
import { commonTryAgain } from "../../copy/gen/common";
import { sharedRefreshFailed } from "../../copy/gen/shared";
import { companyName } from "../../format";
import type { AsyncResource } from "../../hooks/useAsyncResource";
import { positionPath } from "../../routing/paths";
import {
  Button, CardMessage, Content, Dialog, DialogBody, DialogFoot, DialogHead, Msg, ResourceLoadState, RouterLink,
  useEscapeLayer, useToast,
} from "../../ui";

/** The most characters one entry holds (the route refuses more). */
const WORDS_MAX = 600;
/** How many entries a long list shows before the rest is asked for. */
const FIRST = 5;

/** A failed write: what failed and the message to fall back on, put into
 *  words at render, so state never holds text. */
interface Failure {
  cause: unknown;
  fallback: () => string;
}

const failureText = ({ cause, fallback }: Failure) => errorText(cause, fallback());

/** An entry that was deleted, or that an assistant corrected under a new id,
 *  since the list was read. */
const isGone = (cause: unknown) => cause instanceof ApiError && cause.code === "told-not-found";

export function ToldCard({ told }: { told: AsyncResource<ToldEverything> }) {
  if (told.error) {
    return <ResourceLoadState error={told.error} failed={aiToldCardLoadFailed()} onRetry={told.retry} />;
  }
  // Nothing while it loads: most people have told an assistant nothing yet,
  // and a loading line for a card that then does not come is noise.
  if (!told.data) return null;
  const readAgain = () => void told.refresh({ preserveData: true });
  return (
    <ToldList
      items={told.data.items}
      behind={told.refreshError !== null}
      onAnswer={(next) => {
        told.mutate(() => next);
        // This list is newer than the read that failed: reading again clears what it said.
        if (told.refreshError) readAgain();
      }}
      onStale={readAgain}
    />
  );
}

function ToldList({ items, behind, onAnswer, onStale }: {
  items: ToldItem[];
  /** Reading the list again failed, so it may not show what is kept now. */
  behind: boolean;
  /** The whole list, as a write left it. */
  onAnswer: (next: ToldEverything) => void;
  /** The list on screen is behind what is kept: read it again. */
  onStale: () => void;
}) {
  const { toast } = useToast();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [whole, setWhole] = useState(false);
  const [deleting, setDeleting] = useState<ToldItem | "all" | null>(null);
  // The entries being corrected, each with its place in the list: their forms
  // hold what the person typed, so they stay when the list loses them.
  const [open, setOpen] = useState<{ item: ToldItem; at: number }[]>([]);
  const headingId = useId();
  const list = useRef<HTMLUListElement>(null);

  // Top picks' Remove may delete everything and draw the card anew. An answer
  // that was on its way then must not bring the entries back.
  const drawn = useRef(false);
  useEffect(() => {
    drawn.current = true;
    return () => { drawn.current = false; };
  }, []);

  // The entry the keyboard goes to once the list is drawn again, where the
  // write took away the control that was pressed.
  const landOn = useRef<number | undefined>(undefined);
  useEffect(() => {
    const id = landOn.current;
    if (id === undefined) return;
    landOn.current = undefined;
    list.current?.querySelector<HTMLElement>(`[data-told="${id}"]`)?.focus();
  }, [items, open]);

  const answered = (next: ToldEverything, land?: number) => {
    if (!drawn.current) return;
    landOn.current = land;
    if (next.items.findIndex((one) => one.id === land) >= FIRST) setWhole(true);
    onAnswer(next);
  };

  // Each write answers with the whole list, so they go one at a time, in the
  // order they were pressed: two at once could land out of order. No control is
  // disabled meanwhile, since a disabled one drops the keyboard's place.
  const last = useRef<Promise<unknown>>(Promise.resolve());
  const inTurn = <T,>(send: () => Promise<T>): Promise<T> => {
    const mine = last.current.then(send);
    last.current = mine.catch(() => undefined);
    return mine;
  };

  const change = async (item: ToldItem, how: { pinned: boolean } | { hidden: false }) => {
    setFailure(null);
    try {
      const next = await inTurn(() => api.changeTold(item.id, how));
      // Restore is gone from the entry it gave back; Pin stays and keeps the focus.
      answered(next, "hidden" in how ? item.id : undefined);
    } catch (cause) {
      setFailure({ cause, fallback: aiToldCardSaveFailed });
      if (isGone(cause)) onStale();
    }
  };

  const correct = async (item: ToldItem, words: string) => {
    setFailure(null);
    const next = await inTurn(() => api.correctTold(item.id, words));
    // The corrected entry stands under a new id. Words another entry holds
    // already join that one instead.
    const before = new Set(items.map((one) => one.id));
    const corrected = next.items.find((one) => !before.has(one.id)) ?? next.items.find((one) => one.words === words);
    answered(next, corrected?.id);
  };

  const remove = async (what: ToldItem | "all") => {
    let next: ToldEverything;
    if (what === "all") {
      await inTurn(() => api.deleteEverythingTold());
      next = { items: [] };
    } else {
      next = await inTurn(() => api.deleteTold(what.id));
    }
    setDeleting(null);
    setFailure(null);
    if (what === "all") setOpen([]);
    if (next.items.length === 0) toast({ key: "told", text: aiToldCardDeleted() });
    const place = what === "all" ? 0 : Math.max(0, items.findIndex((one) => one.id === what.id));
    answered(next, next.items[Math.min(place, next.items.length - 1)]?.id);
  };

  const removeGone = (cause: unknown) => {
    setDeleting(null);
    setFailure({ cause, fallback: aiToldCardDeleteFailed });
    onStale();
  };

  const edit = (item: ToldItem, editing: boolean) => {
    const at = items.findIndex((one) => one.id === item.id);
    if (editing) {
      setOpen((was) => [...was, { item, at }]);
      return;
    }
    // Its row goes with the form when the list no longer has it.
    if (at < 0) {
      const place = open.find((one) => one.item.id === item.id)?.at ?? 0;
      landOn.current = items[Math.min(place, items.length - 1)]?.id;
    }
    setOpen((was) => was.filter((one) => one.item.id !== item.id));
  };

  if (items.length === 0 && open.length === 0) return null;

  const long = items.length > FIRST;
  const shown = long && !whole ? items.slice(0, FIRST) : [...items];
  for (const { item, at } of [...open].sort((one, other) => one.at - other.at)) {
    if (shown.some((one) => one.id === item.id)) continue;
    shown.splice(at, 0, items.find((one) => one.id === item.id) ?? item);
  }
  return (
    <section className="intel-card" aria-labelledby={headingId} data-testid="told-card">
      <div className="intel-head intel-told-head">
        <h2 id={headingId}>{aiToldCardTitle()}</h2>
        <p className="intel-told-intro">{aiToldCardIntro()}</p>
      </div>

      <ul className="intel-told-list" ref={list}>
        {shown.map((item) => (
          <ToldEntry
            key={item.id}
            item={item}
            editing={open.some((one) => one.item.id === item.id)}
            onEditing={(editing) => edit(item, editing)}
            onCorrect={(words) => correct(item, words)}
            onPin={() => void change(item, { pinned: !item.pinned })}
            onRestore={() => void change(item, { hidden: false })}
            onDelete={() => setDeleting(item)}
            onStale={onStale}
          />
        ))}
      </ul>

      {items.length > 1 && (
        <div className="intel-told-foot">
          {long && (
            <Button variant="link" className="ui-btn-quiet" aria-expanded={whole} onClick={() => setWhole((was) => !was)}>
              {whole ? aiToldCardShowFewer() : aiToldCardShowAll({ count: items.length })}
            </Button>
          )}
          <Button variant="danger" size="sm" className="intel-told-delete-all" onClick={() => setDeleting("all")}>
            {aiToldCardDeleteAll()}
          </Button>
        </div>
      )}

      {failure && <CardMessage role="alert">{failureText(failure)}</CardMessage>}
      {behind && (
        <CardMessage role="status">
          {sharedRefreshFailed()}{" "}
          <Button variant="link" className="ui-btn-quiet" onClick={onStale}>{commonTryAgain()}</Button>
        </CardMessage>
      )}

      {deleting && (
        <DeleteDialog what={deleting} onCancel={() => setDeleting(null)} onDelete={() => remove(deleting)} onGone={removeGone} />
      )}
    </section>
  );
}

/** One thing the person said, with what is known about it under it. */
function ToldEntry({ item, editing, onEditing, onCorrect, onPin, onRestore, onDelete, onStale }: {
  item: ToldItem;
  editing: boolean;
  onEditing: (editing: boolean) => void;
  /** Rejects when the correction did not go through. */
  onCorrect: (words: string) => Promise<void>;
  onPin: () => void;
  onRestore: () => void;
  onDelete: () => void;
  onStale: () => void;
}) {
  const [earlier, setEarlier] = useState(false);
  const wordsId = useId();
  const earlierId = useId();
  const correctButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  useEffect(() => {
    if (editing || !returnFocus.current) return;
    returnFocus.current = false;
    correctButton.current?.focus();
  }, [editing]);

  return (
    <li className="intel-told-entry" data-told={item.id} data-forgotten={item.hidden || undefined} tabIndex={-1}>
      {editing ? (
        <CorrectForm
          words={item.words}
          onSave={onCorrect}
          onClose={(stale) => {
            returnFocus.current = true;
            onEditing(false);
            if (stale) onStale();
          }}
        />
      ) : (
        <>
          <div className="intel-told-copy">
            <p className="intel-told-words" id={wordsId}><Content text={item.words} /></p>
            <ToldFacts item={item} />
            {item.hidden && <p className="intel-told-forgotten">{aiToldCardForgotten()}</p>}
            {item.earlier.length > 0 && (
              <>
                <Button
                  variant="link"
                  className="ui-btn-quiet intel-told-disclose"
                  aria-expanded={earlier}
                  aria-controls={earlierId}
                  onClick={() => setEarlier((was) => !was)}
                >
                  {aiToldCardEarlier({ count: item.earlier.length })}
                </Button>
                <ul className="intel-told-earlier" id={earlierId} hidden={!earlier}>
                  {item.earlier.map((one, i) => <li key={i}><Content text={one.words} /></li>)}
                </ul>
              </>
            )}
          </div>
          <div className="intel-told-acts">
            {item.hidden ? (
              <Button variant="link" className="ui-btn-quiet" aria-describedby={wordsId} onClick={onRestore}>
                {aiToldCardRestore()}
              </Button>
            ) : (
              <>
                <Button ref={correctButton} variant="link" className="ui-btn-quiet" aria-describedby={wordsId} onClick={() => onEditing(true)}>
                  {aiToldCardCorrect()}
                </Button>
                <Button variant="link" className="ui-btn-quiet" aria-describedby={wordsId} onClick={onPin}>
                  {item.pinned ? aiToldCardUnpin() : aiToldCardPin()}
                </Button>
              </>
            )}
            <Button variant="link" className="ui-btn-quiet" aria-describedby={wordsId} onClick={onDelete}>
              {aiToldCardDelete()}
            </Button>
          </div>
        </>
      )}
    </li>
  );
}

/** When it was said, who wrote it down, the role it came up on, and the pin. */
function ToldFacts({ item }: { item: ToldItem }) {
  const day = date(item.told_at);
  const role = item.role;
  return (
    <ul className="intel-told-facts">
      <li>{item.told_at_exact ? day : aiToldCardOrEarlier({ date: day })}</li>
      <li>{aiToldCardBy({ by: item.made_by === "person" ? "person" : item.host ?? "other" })}</li>
      {role?.title && role.company && (
        <li>
          <Msg
            of={aiToldCardRole}
            elems={{
              title: role.job_id === null ? <Content text={role.title} /> : (
                <RouterLink variant="link" to={positionPath(role.company, role.job_id)}><Content text={role.title} /></RouterLink>
              ),
              company: <Content text={companyName(role.company)} />,
            }}
          />
        </li>
      )}
      {item.pinned && <li>{aiToldCardPinned()}</li>}
    </ul>
  );
}

/** An entry said in new words, in its own place. Too long is marked and said
 *  under the field, never cut, so a pasted text loses nothing unseen. */
function CorrectForm({ words, onSave, onClose }: {
  words: string;
  onSave: (words: string) => Promise<void>;
  /** `stale` when the entry turned out to be gone. */
  onClose: (stale: boolean) => void;
}) {
  const [draft, setDraft] = useState(words);
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const noteId = useId();
  useEffect(() => {
    const element = field.current;
    element?.focus();
    element?.setSelectionRange(element.value.length, element.value.length);
  }, []);

  // An entry that is gone keeps its form and what was typed, to copy from: the
  // list is read again only once the form is closed.
  const close = () => onClose(failure !== null && isGone(failure.cause));
  useEscapeLayer(true, saving ? undefined : close, "page");

  const next = draft.trim();
  const tooLong = [...next].length > WORDS_MAX;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving || next === "" || tooLong) return;
    if (next === words.trim()) return close();
    setSaving(true);
    setFailure(null);
    try {
      await onSave(next);
      onClose(false);
    } catch (cause) {
      setFailure({ cause, fallback: aiToldCardSaveFailed });
      setSaving(false);
    }
  };

  return (
    <form className="ledger-form intel-told-form" onSubmit={(event) => void submit(event)}>
      <div>
        <label htmlFor={id}>{aiToldCardField()}</label>
        <textarea
          ref={field}
          id={id}
          rows={3}
          value={draft}
          readOnly={saving}
          aria-invalid={tooLong || undefined}
          aria-describedby={tooLong ? noteId : undefined}
          onChange={(event) => setDraft(event.target.value)}
        />
        {tooLong && <span className="intel-picks-field-note" id={noteId} role="alert">{aiToldCardTooLong({ max: WORDS_MAX })}</span>}
      </div>
      {failure && <p className="ledger-form-error" role="alert">{failureText(failure)}</p>}
      <div className="ledger-form-actions">
        <Button size="sm" onClick={close} disabled={saving}>{aiAimLineCancel()}</Button>
        <Button size="sm" className="ui-btn-strong" type="submit" disabled={saving || next === "" || tooLong}>{aiAimLineSave()}</Button>
      </div>
    </form>
  );
}

/** Deleting one entry, or all of them, asked first: neither can be undone. */
function DeleteDialog({ what, onCancel, onDelete, onGone }: {
  what: ToldItem | "all";
  onCancel: () => void;
  /** Rejects when nothing was deleted. */
  onDelete: () => Promise<void>;
  onGone: (cause: unknown) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const remove = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await onDelete();
    } catch (cause) {
      if (isGone(cause)) return onGone(cause);
      setFailure({ cause, fallback: aiToldCardDeleteFailed });
      setBusy(false);
    }
  };
  const title = what === "all" ? aiToldCardDeleteAllTitle() : aiToldCardDeleteTitle();
  return (
    <Dialog isOpen onClose={busy ? () => undefined : onCancel} label={title} size="small" closeOnScrim={false} className="app-overlay">
      <DialogHead><h2>{title}</h2></DialogHead>
      <DialogBody className="intel-told-question">
        {what !== "all" && <blockquote><Content text={what.words} /></blockquote>}
        <p>{what === "all" ? aiToldCardDeleteAllNote() : aiToldCardDeleteNote({ earlier: what.earlier.length > 0 ? "yes" : "no" })}</p>
        {failure && <p className="ledger-form-error" role="alert">{failureText(failure)}</p>}
      </DialogBody>
      <DialogFoot>
        <Button onClick={onCancel} disabled={busy}>{aiAimLineCancel()}</Button>
        <Button variant="danger" onClick={() => void remove()} disabled={busy}>
          {what === "all" ? aiToldCardDeleteAll() : aiToldCardDelete()}
        </Button>
      </DialogFoot>
    </Dialog>
  );
}
