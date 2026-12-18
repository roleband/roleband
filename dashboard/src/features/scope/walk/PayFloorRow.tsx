import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { PayFloor } from "../../../api";
import { api } from "../../../api";
import { decimalMark, parseNumber } from "../../../copy/format";
import { fmtMoney } from "../../../money";
import { useWriteQueue } from "../../../hooks/useWriteQueue";
import { Button, Icon, useEscapeLayer } from "../../../ui";
import { Select } from "../../../ui/Select";
import {
  profilePayFloorRowAYearBase,
  profilePayFloorRowAddAPayFloor,
  profilePayFloorRowCancel,
  profilePayFloorRowChecking,
  profilePayFloorRowComparedWherePayIsStated,
  profilePayFloorRowCouldNotRemoveThePay,
  profilePayFloorRowCouldNotSaveThePay,
  profilePayFloorRowCouldnTReadYourPay,
  profilePayFloorRowCurrency,
  profilePayFloorRowEnterAYearlyAmountLike,
  profilePayFloorRowLowestYearlyBasePay,
  profilePayFloorRowMinimumYearlyBasePay,
  profilePayFloorRowNoRolesAreHidden,
  profilePayFloorRowPayFloor,
  profilePayFloorRowPayFloor2,
  profilePayFloorRowRetry,
  profilePayFloorRowRetryReadingThePayFloor,
  profilePayFloorRowSaveFloor,
  profilePayFloorRowSetFloor,
  profilePayFloorRowSetYourPayFloor,
  profileScopeSectionRemove,
} from "../../../copy/gen/profile";

/* The pay floor, the Summary's one OPTIONAL answer. Not a Walk
   question: disclosed pay exists only in some postings and some countries, so
   for many people it does nothing. It narrows nothing
   either: the funnel and the Board never read it. Saved on its own, apart
   from the Walk's save, because it is not part of the scope. In first-run
   setup (`held`) it saves nothing: Save and Remove change only what the row
   shows, and setup's Start writes it after the scope, so Start stays the one
   save and "Set up later" leaves nothing behind.

   Save and Remove are two writers of one setting, so both go through one
   write queue: the setting ends as the last thing the person asked for, not
   whichever request the server answered last.

   The editor reads the amount back as it is typed, on one line under the
   fields: what to write while the box is empty, the amount it will set once
   it reads as one, and why not once it cannot (a separator just typed after
   an amount is still being typed, not a mistake). Set is offered only for an
   amount it can set: dimmed until then, and the band's action once it can,
   never a second primary beside the Summary's way out. */

/** Every region the app ships writes pay in one of these (locales.json). */
const CURRENCIES = ["USD", "CAD", "GBP", "EUR", "CHF", "AUD", "SGD", "INR", "JPY", "CNY", "KRW", "MXN", "ARS", "COP"];

/** The country of each currency above, by the scope catalog's country slug. */
const COUNTRY_CURRENCY: Record<string, string> = {
  united_states: "USD", canada: "CAD", uk: "GBP", switzerland: "CHF", australia: "AUD",
  singapore: "SGD", india: "INR", japan: "JPY", china: "CNY", south_korea: "KRW",
  mexico: "MXN", argentina: "ARS", colombia: "COP",
  ...Object.fromEntries([
    "austria", "belgium", "croatia", "cyprus", "estonia", "finland", "france", "germany", "greece",
    "ireland", "italy", "latvia", "lithuania", "luxembourg", "malta", "netherlands", "portugal",
    "slovakia", "slovenia", "spain",
  ].map((country) => [country, "EUR"])),
};

/** The currency a new floor starts in: that of the first chosen place inside a
    country the menu has a currency for, walking up from a metro or city to its
    country. USD when none is. */
export function currencyForPlaces(
  places: Iterable<string>,
  locations: readonly { slug: string; parent: string | null }[],
): string {
  const parentOf = new Map(locations.map((location) => [location.slug, location.parent]));
  for (const place of places) {
    for (let at: string | null | undefined = place, hops = 0; at && hops < 6; at = parentOf.get(at), hops += 1) {
      const currency = COUNTRY_CURRENCY[at];
      if (currency) return currency;
    }
  }
  return "USD";
}

/** The backend's `PAY_FLOOR_MAX` (settings_store.py): above it the API
    answers 422, so the form says so before sending. */
const PAY_FLOOR_MAX = 100_000_000;

/** A yearly amount as people write one in the reader's region: "250,000" or
    "250,000.00" in en-US, "250.000" or "250.000,00" in es-ES, "250 000",
    "250k" or "1.5m" ("1,5m" in es-ES; the app itself prints "$250K"). Whole
    units, read by the region's own reader (`parseNumber`). At most two
    decimals, so an amount another region writes with a thousands separator is
    never read as a few hundred: "250.000" is refused where "." is the decimal
    mark, and "250,000" where "," is. Where "." is the decimal mark a comma
    only ever groups, wherever it stands ("2,50,000"). A separator at the end
    is an amount still being typed: "250," is on its way to 250,000, never 250. */
export function parseAmount(raw: string): number | null {
  if (/[.,]\s*$/.test(raw)) return null;
  const match = /^(.+?)([km])?$/i.exec(raw.replace(/\s/g, ""));
  if (!match) return null;
  const decimal = decimalMark();
  const typed = decimal === "." ? match[1].replace(/,/g, "") : match[1];
  const [whole, fraction = "", ...more] = typed.split(decimal);
  if (!whole || more.length > 0 || fraction.length > 2) return null;
  const value = parseNumber(typed);
  if (Number.isNaN(value)) return null;
  const unit = { k: 1_000, m: 1_000_000 }[(match[2] ?? "").toLowerCase()] ?? 1;
  const amount = Math.round(value * unit);
  return amount > 0 && amount <= PAY_FLOOR_MAX ? amount : null;
}

/** The hint's example, written as the reader's region writes numbers. */
const EXAMPLE = 250_000;

export function PayFloorRow({
  floor, status, onRetry, onChange, held = false, startCurrency = "USD",
}: {
  floor: PayFloor | null;
  /** The stored floor's read: nothing is offered until it is known, or "Add"
      over a floor that failed to load would overwrite it. */
  status: "loading" | "error" | "ready";
  onRetry: () => void;
  onChange: (floor: PayFloor | null) => void;
  held?: boolean;
  /** The currency the editor opens in when there is no floor yet. */
  startCurrency?: string;
}) {
  const [editing, setEditing] = useState(false);
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [error, setError] = useState<string | null>(null);
  const readingId = useId();
  const { exclusive, writing } = useWriteQueue("pay-floor");
  const inputRef = useRef<HTMLInputElement>(null);
  const openRef = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);

  // Focus follows the editor: into the amount on open, back to the opener on
  // close, as the aim line does (AimLine.tsx).
  useEffect(() => {
    if (editing) inputRef.current?.focus();
    else if (returnFocus.current) {
      returnFocus.current = false;
      openRef.current?.focus();
    }
  }, [editing]);

  const open = () => {
    setAmount(floor ? String(floor.amount) : "");
    setCurrency(floor?.currency ?? startCurrency);
    setError(null);
    setEditing(true);
  };
  const close = () => {
    returnFocus.current = true;
    setEditing(false);
  };
  useEscapeLayer(editing, writing ? undefined : close, "page");

  /* Held, an amount typed but not yet set still counts when the person moves
     on without pressing Set: leaving the Summary unmounts the row, and a valid
     amount left in the box is what they meant. Cancel and Escape close the
     editor first, so they keep nothing. */
  const pending = useRef<PayFloor | null>(null);
  const parsedNow = editing ? parseAmount(amount) : null;
  const typed = amount.trim();
  const unfinished = /[.,]$/.test(typed) && parseAmount(typed.slice(0, -1)) != null;
  const reading = parsedNow != null ? "ready" : typed === "" || unfinished ? "hint" : "invalid";
  pending.current = held && parsedNow != null ? { amount: parsedNow, currency } : null;
  const keep = useRef(onChange);
  keep.current = onChange;
  useEffect(() => () => {
    if (pending.current) keep.current(pending.current);
  }, []);

  const run = (write: () => Promise<{ pay_floor: PayFloor | null }>, failed: string) => {
    setError(null);
    exclusive(["pay-floor"], write)
      .then((result) => {
        onChange(result.pay_floor);
        close();
      })
      .catch(() => setError(failed));
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    const parsed = parseAmount(amount);
    // Set waits for an amount, and the line under the fields says why.
    if (parsed == null) return;
    const next = { amount: parsed, currency };
    run(held ? async () => ({ pay_floor: next }) : () => api.savePayFloor(next), profilePayFloorRowCouldNotSaveThePay());
  };

  // A stored currency outside the list is offered as it is, never quietly
  // swapped for USD by an Adjust that changed only the amount.
  const options = (CURRENCIES.includes(currency) ? CURRENCIES : [currency, ...CURRENCIES])
    .map((value) => ({ value, label: value }));

  return (
    <section className="walk-summary-block walk-summary-pay" aria-labelledby="walk-pay-floor-title">
      <h3 className="walk-summary-section-title" id="walk-pay-floor-title">{profilePayFloorRowPayFloor()}</h3>
      {editing ? (
        <form className="walk-floor-form" onSubmit={save} aria-label={profilePayFloorRowPayFloor2()}>
          <div className="walk-floor-fields">
            <input
              ref={inputRef}
              className="walk-floor-amount"
              aria-label={profilePayFloorRowLowestYearlyBasePay()}
              aria-describedby={readingId}
              aria-invalid={reading === "invalid" || undefined}
              inputMode="numeric"
              placeholder="250000"
              value={amount}
              disabled={writing}
              onChange={(event) => {
                setAmount(event.target.value);
                setError(null);
              }}
            />
            <Select label={profilePayFloorRowCurrency()} value={currency} onChange={setCurrency} options={options} disabled={writing} />
            <span className="walk-floor-unit">{profilePayFloorRowAYearBase()}</span>
          </div>
          <p id={readingId} className="walk-floor-reading" data-reading={reading}>
            {reading === "ready" && parsedNow != null ? (
              <>
                <Icon name="check" size={14} />
                {profilePayFloorRowSetYourPayFloor({ choice: "yes", amount: fmtMoney(parsedNow, currency) })}
              </>
            ) : (
              <>
                {reading === "invalid" && <Icon name="alertCircle" size={14} />}
                {profilePayFloorRowEnterAYearlyAmountLike({ amount: EXAMPLE })}
              </>
            )}
          </p>
          {/* Read out only when the amount stops reading as one: the amount
              itself changes with every key, and its line is the field's
              description, read with the field. */}
          <span className="sr-only" aria-live="polite">
            {reading === "invalid" ? profilePayFloorRowEnterAYearlyAmountLike({ amount: EXAMPLE }) : ""}
          </span>
          <div className="walk-floor-actions">
            <Button
              type="submit"
              variant="ghost"
              className="ui-btn-strong"
              disabled={writing || reading !== "ready"}
            >
              {held ? profilePayFloorRowSetFloor() : profilePayFloorRowSaveFloor({ choice: (writing) ? "yes" : "no" })}
            </Button>
            <Button variant="link" className="ui-btn-quiet" onClick={close} disabled={writing}>
              {profilePayFloorRowCancel()}
            </Button>
            {floor && (
              <Button
                variant="link"
                className="ui-btn-quiet"
                disabled={writing}
                onClick={() => run(held ? async () => ({ pay_floor: null }) : api.clearPayFloor, profilePayFloorRowCouldNotRemoveThePay())}
              >
                {profileScopeSectionRemove()}
              </Button>
            )}
          </div>
          {error && <p className="walk-floor-error" role="alert">{error}</p>}
        </form>
      ) : status === "loading" ? (
        <span className="walk-fact-text walk-floor-pending">{profilePayFloorRowChecking()}</span>
      ) : status === "error" ? (
        <>
          <span className="walk-fact-text">{profilePayFloorRowCouldnTReadYourPay()}</span>
          <Button variant="link" className="ui-btn-quiet walk-summary-adjust" aria-label={profilePayFloorRowRetryReadingThePayFloor()} onClick={onRetry}>
            {profilePayFloorRowRetry()}
          </Button>
        </>
      ) : (
        <>
          <Button
            ref={openRef}
            size="lg"
            className="ui-btn-strong ui-btn-tile"
            aria-label={profilePayFloorRowAddAPayFloor({ choice: (floor) ? "yes" : "no" })}
            aria-expanded={false}
            onClick={open}
          >
            <Icon name="sliders" size={20} />
            <span className="ui-btn-tile-copy">
              <span className="ui-btn-tile-title" data-selection={floor ? "content" : undefined}>{profilePayFloorRowSetYourPayFloor({ choice: (floor) ? "yes" : "no", amount: (floor) ? String(fmtMoney(floor.amount, floor.currency)) : "" })}</span>
              <span className="ui-btn-tile-description">{profilePayFloorRowMinimumYearlyBasePay({ choice: (floor) ? "yes" : "no" })}</span>
            </span>
            <Icon name="chevronDown" />
          </Button>
        </>
      )}
      <p className="walk-note">{profilePayFloorRowComparedWherePayIsStated()}</p>
      <p className="walk-note">{profilePayFloorRowNoRolesAreHidden()}</p>
    </section>
  );
}
