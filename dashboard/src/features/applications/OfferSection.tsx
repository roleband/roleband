import { Fragment, useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api, type ApplicationCard, type KeptOffer, type OfferWrite } from "../../api";
import { errorText } from "../../api/errorText";
import { calendarDay, date as formatDate } from "../../copy/format";
import { applicationsCaptureFailedOn } from "../../copy/gen/applications";
import { useWriteQueue } from "../../hooks/useWriteQueue";
import { Button, Msg, ResourceLoadState, Select, useToast } from "../../ui";
import { Content } from "../../ui/Content";
import {
  offersBase,
  offersBonus,
  offersBonusShare,
  offersBonusValue,
  offersCompare,
  offersCompareNone,
  offersEdit,
  offersEquity,
  offersEstimated,
  offersEstimatedBy,
  offersExpires,
  offersFieldSignOnFirst,
  offersFieldSignOnSecond,
  offersLoadFailed,
  offersLoading,
  offersNone,
  offersNotGiven,
  offersNotes,
  offersNotesFailed,
  offersNotesHint,
  offersRangeBase,
  offersRangeOnTarget,
  offersRangeTotal,
  offersRecord,
  offersRemove,
  offersRemoveConfirm,
  offersRemoveKeep,
  offersRetry,
  offersSaveFailed,
  offersStarts,
  offersStated,
  offersStockHeld,
  offersTotal,
  offersUseStock,
  offersValued,
  offersVestingAssumed,
} from "../../copy/gen/offers";
import { OfferDialog } from "./OfferDialog";
import "./offers.css";
import {
  bonusPct,
  deadlineLeft,
  equityMissing,
  estimatedWhy,
  offerMoney,
  offerChoice,
  offerName,
  placement,
  rangeText,
  statedFigure,
  statedWhy,
} from "./offerView";
import { useUnsavedWords } from "./unsavedWords";

type Measure = NonNullable<KeptOffer["comparison"]["stated"]["measure"]>;

/** One cell's lines: the main figure, and a quieter note under it. */
function Cell({ main, note }: { main: ReactNode; note?: string | null }) {
  return (
    <td>
      <span className="app-offer-value">{main}</span>
      {note && <span className="app-offer-note">{note}</span>}
    </td>
  );
}

function measured(measure: Measure | null | undefined, currency: string): { main: string; note: string | null } {
  if (!measure) return { main: "—", note: null };
  return { main: rangeText(measure, currency), note: placement(measure, currency) };
}

/** The offers side by side, a column each: their figures, then what the
 *  posting states, then what is estimated, each under its own heading and
 *  never in one row with the other. */
function OfferTable({ offers, now }: { offers: readonly KeptOffer[]; now: Date }) {
  const figure = (offer: KeptOffer, amount: number | null | undefined) =>
    offerMoney(amount, offer.currency) ?? offersNotGiven();
  const rows: { label: string; cell: (offer: KeptOffer) => ReactNode }[] = [
    { label: offersBase(), cell: (o) => <Cell main={figure(o, o.comparison.offer?.base)} /> },
    {
      label: offersBonus(),
      cell: (o) => {
        const amount = offerMoney(o.comparison.offer?.bonus, o.currency);
        const pct = bonusPct(o);
        // A percent typed without a base has no amount, and is shown alone.
        const main = amount && pct ? offersBonusValue({ amount, pct }) : pct ? offersBonusShare({ pct }) : offersNotGiven();
        return <Cell main={main} />;
      },
    },
    {
      label: offersEquity(),
      cell: (o) => {
        const figures = o.comparison.offer;
        const note = equityMissing(figures?.equity_missing ?? null, o.currency)
          ?? (figures?.equity != null && figures.vesting_from === "assumed" ? offersVestingAssumed() : null)
          ?? (figures?.valued ? offersValued({ valued: figures.valued }) : null);
        return <Cell main={figure(o, figures?.equity)} note={note} />;
      },
    },
    { label: offersTotal(), cell: (o) => <Cell main={figure(o, o.comparison.offer?.total)} /> },
    // Each year's sign-on as typed: a second year is shown without a first.
    { label: offersFieldSignOnFirst(), cell: (o) => <Cell main={figure(o, o.terms?.sign_on[0])} /> },
    { label: offersFieldSignOnSecond(), cell: (o) => <Cell main={figure(o, o.terms?.sign_on[1])} /> },
    { label: offersStarts(), cell: (o) => <Cell main={o.start_date ? calendarDay(o.start_date) : offersNotGiven()} /> },
    {
      label: offersExpires(),
      cell: (o) => o.expires_at
        ? <Cell main={formatDate(o.expires_at, "weekday")} note={deadlineLeft(o.expires_at, now)} />
        : <Cell main={offersNotGiven()} />,
    },
  ];

  const stated = (o: KeptOffer) => {
    const why = statedWhy(o.comparison.stated, o.currency);
    const shown = measured(o.comparison.stated.measure, o.comparison.stated.currency ?? o.currency);
    return why ? <Cell main={o.comparison.stated.measure ? shown.main : "—"} note={why} /> : <Cell {...shown} />;
  };
  // A band of base pay, one of total pay and one of on-target earnings are
  // different figures: each gets its own row, so two offers' bands are never
  // read as one kind.
  const statedRows = (["base", "total", "on_target"] as const).filter(
    (figure) => offers.some((o) => statedFigure(o.comparison.stated) === figure),
  );
  const rangeLabel = { base: offersRangeBase, total: offersRangeTotal, on_target: offersRangeOnTarget };
  const estimatedRow = (o: KeptOffer, which: "base" | "total") => {
    const estimated = o.comparison.estimated;
    const why = estimatedWhy(estimated, o);
    const shown = measured(estimated[which], estimated.currency ?? o.currency);
    // The reason it is not compared is said once, under the first range.
    return <Cell main={shown.main} note={why ? (which === "base" ? why : null) : shown.note} />;
  };

  return (
    <table className="app-offer-table" data-columns={offers.length}>
      <thead>
        <tr>
          <td />
          {offers.map((o) => (
            <th key={o.id} scope="col">
              {o.role ? <Content text={offerName(o)} /> : offerName(o)}
              {o.role && <span className="app-offer-note"><Content text={o.role.title} /></span>}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.label}>
            <th scope="row">{row.label}</th>
            {offers.map((o) => <Fragment key={o.id}>{row.cell(o)}</Fragment>)}
          </tr>
        ))}
      </tbody>
      <tbody className="app-offer-evidence" data-kind="stated">
        <tr>
          <th scope="colgroup" colSpan={offers.length + 1} className="eyebrow">{offersStated()}</th>
        </tr>
        {statedRows.map((figure) => (
          <tr key={figure}>
            <th scope="row">{rangeLabel[figure]()}</th>
            {offers.map((o) => (
              <Fragment key={o.id}>{statedFigure(o.comparison.stated) === figure ? stated(o) : <Cell main="—" />}</Fragment>
            ))}
          </tr>
        ))}
      </tbody>
      <tbody className="app-offer-evidence" data-kind="estimated">
        <tr>
          <th scope="colgroup" colSpan={offers.length + 1} className="eyebrow">{offersEstimated()}</th>
        </tr>
        <tr className="app-offer-source">
          <td />
          {offers.map((o) => (
            <td key={o.id}>{o.comparison.estimated.source ? offersEstimatedBy({ source: o.comparison.estimated.source }) : null}</td>
          ))}
        </tr>
        <tr>
          <th scope="row">{offersRangeBase()}</th>
          {offers.map((o) => <Fragment key={o.id}>{estimatedRow(o, "base")}</Fragment>)}
        </tr>
        <tr>
          <th scope="row">{offersRangeTotal()}</th>
          {offers.map((o) => <Fragment key={o.id}>{estimatedRow(o, "total")}</Fragment>)}
        </tr>
      </tbody>
    </table>
  );
}

/** The offer an application holds, in the Workspace at Offer and Accepted:
 *  its terms against the pay the posting states and the pay estimated for
 *  the role, another offer beside it when one is picked, and the person's
 *  negotiation notes. Its own read, `GET /api/offers`, so the page's other
 *  blocks do not wait on it. */
export function OfferSection({ card, now }: { card: ApplicationCard; now: Date }) {
  const [offers, setOffers] = useState<KeptOffer[] | null>(null);
  const [placeCountries, setPlaceCountries] = useState<string[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [editing, setEditing] = useState(false);
  const [beside, setBeside] = useState("");
  const { type: typeNotes, send: sendNotes, words: notes } = useUnsavedWords<string>(`offer-notes:${card.job_id}`);
  const { keyed } = useWriteQueue("offer-notes");
  const { toast } = useToast();
  const [said, setSaid] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  const notesId = useId();

  const load = useCallback(async () => {
    try {
      const { offers: kept, place_countries } = await api.offers();
      setOffers(kept);
      setPlaceCountries(place_countries);
      setLoadFailed(false);
    } catch {
      setLoadFailed(true);
    }
  }, []);
  // Notes typed on the last visit can still be saving: the offer is read once
  // they are, with the notes and the revision that save left.
  const queue = String(card.job_id);
  useEffect(() => {
    void keyed(queue, load);
  }, [keyed, queue, load]);

  const mine = offers?.find((o) => o.role?.job_id === card.job_id) ?? null;
  const stock = offers?.find((o) => o.role == null) ?? null;
  const others = (offers ?? []).filter((o) => o !== mine);
  const other = others.find((o) => String(o.id) === beside) ?? null;
  const shownNotes = notes ?? mine?.notes ?? "";

  const replace = (offer: KeptOffer) => setOffers((was) => [...(was ?? []).filter((o) => o.id !== offer.id), offer]);
  const failedWith = async (error: unknown, fallback: string) => {
    setSaid(errorText(error, fallback));
    await load();
  };

  const save = async (write: OfferWrite): Promise<boolean> => {
    try {
      const { offer } = await api.writeOffer(card.job_id, write);
      replace(offer);
      setSaid(null);
      setEditing(false);
      return true;
    } catch (error) {
      await failedWith(error, offersSaveFailed());
      return false;
    }
  };

  // The offer as it stands now. A save reads it here, not from the render that
  // started it: one that waits on the save before it, or runs as the section
  // leaves, sends the revision that save returned.
  const latest = useRef(mine);
  latest.current = mine;
  const gone = useRef(false);
  const writeNotes = async (typed: string): Promise<boolean> => {
    const offer = latest.current;
    if (!offer) return false;
    if (typed === (offer.notes ?? "")) return true;
    try {
      const { offer: saved } = await api.updateOffer(card.job_id, { revision: offer.revision, notes: typed || null });
      latest.current = saved;
      replace(saved);
      setSaid(null);
      return true;
    } catch (error) {
      // The block that would say so has left: the role is named instead, and
      // the notes wait for the next visit.
      if (gone.current) toast({ key: "offer-notes", tone: "error", text: <Msg of={applicationsCaptureFailedOn} elems={{ title: <Content text={card.title} /> }} /> });
      else await failedWith(error, offersNotesFailed());
      return false;
    }
  };
  // Leaving the notes for Edit starts their save on blur; the form opens on
  // the offer that save returns, or it would send the notes it read before.
  // Saves run one after another, across visits too.
  const saveNotes = () => keyed(queue, () => sendNotes(writeNotes));
  // The page can close with the notes box still focused (another role
  // opened, the cover closed), and a box that goes away is not blurred:
  // notes typed and not yet saved are saved as the section leaves.
  const leaving = useRef(saveNotes);
  leaving.current = saveNotes;
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      void leaving.current();
    };
  }, []);
  const edit = async () => {
    await keyed(queue, async () => {});
    setEditing(true);
  };

  const remove = async () => {
    if (!mine) return;
    setRemoving(false);
    try {
      await api.removeOffer(card.job_id, mine.revision);
      // Gone from the list now: a reload that fails must not bring it back.
      setOffers((was) => (was ?? []).filter((o) => o.id !== mine.id));
      setBeside("");
      typeNotes(null);
      setSaid(null);
      await load();
    } catch (error) {
      await failedWith(error, offersSaveFailed());
    }
  };

  const takeStock = async () => {
    if (!stock) return;
    try {
      const { offer } = await api.attachOffer(card.job_id, stock.revision);
      replace(offer);
      setSaid(null);
    } catch (error) {
      await failedWith(error, offersSaveFailed());
    }
  };

  if (loadFailed && offers == null) {
    return (
      <div className="app-offer" role="group">
        <p className="app-offer-failed">{offersLoadFailed()}</p>
        <Button size="sm" onClick={() => void load()}>{offersRetry()}</Button>
      </div>
    );
  }
  if (offers == null) {
    return (
      <div className="app-offer">
        <ResourceLoadState error={null} loading={offersLoading()} />
      </div>
    );
  }

  return (
    <div className="app-offer">
      {mine ? (
        <>
          <OfferTable offers={other ? [mine, other] : [mine]} now={now} />
          <div className="app-offer-actions">
            {others.length > 0 && (
              <label className="app-offer-compare">
                <span>{offersCompare()}</span>
                <Select
                  label={offersCompare()}
                  value={beside}
                  onChange={setBeside}
                  options={[
                    { value: "", label: offersCompareNone() },
                    ...others.map((o) => ({ value: String(o.id), label: offerChoice(o) })),
                  ]}
                />
              </label>
            )}
            <span className="app-tile-spacer" />
            {removing ? (
              <span className="app-offer-confirm" role="group" aria-label={offersRemoveConfirm()}>
                <span>{offersRemoveConfirm()}</span>
                <Button size="sm" variant="ghost" onClick={() => setRemoving(false)}>{offersRemoveKeep()}</Button>
                <Button size="sm" variant="danger" onClick={() => void remove()}>{offersRemove()}</Button>
              </span>
            ) : (
              <>
                <Button size="sm" variant="ghost" onClick={() => setRemoving(true)}>{offersRemove()}</Button>
                <Button size="sm" onClick={() => void edit()}>{offersEdit()}</Button>
              </>
            )}
          </div>
          <div className="app-offer-notes">
            <label htmlFor={notesId} className="eyebrow">{offersNotes()}</label>
            <textarea
              id={notesId}
              rows={4}
              maxLength={20_000}
              placeholder={offersNotesHint()}
              value={shownNotes}
              onChange={(event) => typeNotes(event.target.value)}
              onBlur={() => void saveNotes()}
            />
          </div>
        </>
      ) : (
        <div className="app-offer-empty">
          <p>{offersNone()}</p>
          <Button size="sm" variant="primary" onClick={() => setEditing(true)}>{offersRecord()}</Button>
          {stock && (
            <p className="app-offer-stock">
              {offersStockHeld()}{" "}
              <Button size="sm" variant="link" onClick={() => void takeStock()}>{offersUseStock()}</Button>
            </p>
          )}
        </div>
      )}
      {said && <p className="app-offer-said" role="alert">{said}</p>}
      {editing && (
        <OfferDialog card={card} offer={mine} placeCountries={placeCountries} onCancel={() => setEditing(false)} onSubmit={save} />
      )}
    </div>
  );
}
