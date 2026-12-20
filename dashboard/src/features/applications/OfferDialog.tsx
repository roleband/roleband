import { FormEvent, useEffect, useId, useRef, useState } from "react";
import type { ApplicationCard, KeptOffer, OfferWrite } from "../../api";
import { number, numberInput, parseNumber } from "../../copy/format";
import { companyName } from "../../format";
import { currencyForPlaces } from "../../money";
import { Button, Dialog, Select, Switch } from "../../ui";
import "../../design/materials/register-material.css";
import {
  offersCancel,
  offersCurrencyInvalid,
  offersDayNone,
  offersDialogEdit,
  offersDialogFor,
  offersDialogNew,
  offersFieldBase,
  offersFieldBonus,
  offersFieldCurrency,
  offersFieldExpires,
  offersFieldGrant,
  offersFieldListed,
  offersFieldPrice,
  offersFieldSignOnFirst,
  offersFieldSignOnSecond,
  offersFieldStart,
  offersFieldStrike,
  offersFieldUnit,
  offersFieldVehicle,
  offersFieldVesting,
  offersFieldVestingYear,
  offersFigureInvalid,
  offersFigureMost,
  offersSave,
  offersSaveFailed,
  offersUnitMoney,
  offersUnitShares,
  offersVehicleOptions,
  offersVehicleRsu,
} from "../../copy/gen/offers";
import { DueField } from "./DueField";
import { dayKey, fromDayKey } from "./monthGrid";

type Vehicle = "rsu" | "options";
type Unit = "dollars" | "shares";
const YEARS = [0, 1, 2, 3] as const;

/** The form's fields, as typed: figures are text until the form is sent. */
interface Fields {
  currency: string;
  base: string;
  bonus: string;
  signOn: [string, string];
  vehicle: Vehicle;
  unit: Unit;
  grant: string;
  strike: string;
  price: string;
  listed: boolean;
  vesting: [string, string, string, string];
  start: string;
  expires: string;
}

const typed = (value: number | null | undefined): string => (value == null ? "" : numberInput(value));

/** The currency a new offer starts in: the posting's, when it states pay,
 *  else that of the person's places. */
function startCurrency(card: ApplicationCard, placeCountries: readonly string[]): string {
  return card.pay_currency ?? currencyForPlaces(placeCountries, []);
}

function fieldsOf(offer: KeptOffer | null, currency = "USD"): Fields {
  const terms = offer?.terms;
  const vesting = terms?.vesting ?? [];
  return {
    currency: offer?.currency ?? currency,
    base: typed(terms?.base),
    bonus: typed(terms?.bonus_pct),
    signOn: [typed(terms?.sign_on[0]), typed(terms?.sign_on[1])],
    vehicle: terms?.vehicle ?? "rsu",
    unit: terms?.grant_unit ?? "dollars",
    grant: typed(terms?.grant),
    strike: typed(terms?.strike),
    price: typed(terms?.price),
    listed: terms?.listed ?? true,
    vesting: [typed(vesting[0]), typed(vesting[1]), typed(vesting[2]), typed(vesting[3])],
    start: offer?.start_date ?? "",
    expires: offer?.expires_at ? dayKey(new Date(offer.expires_at)) : "",
  };
}

/** The most each kind of figure holds, as the engine keeps them: a sum
 *  below 10^13, a bonus up to 1,000% of base, a year vesting up to 100%. */
const MOST = { money: 1e13, bonus: 1000, vesting: 100 } as const;
type Kind = keyof typeof MOST;
const fits = (value: number, kind: Kind): boolean => (kind === "money" ? value < MOST.money : value <= MOST[kind]);

/** A typed figure: null when blank, NaN when it is not a number of 0 or more
 *  that the offer holds. */
function figure(text: string, kind: Kind = "money"): number | null {
  if (!text.trim()) return null;
  const value = parseNumber(text);
  return Number.isFinite(value) && value >= 0 && fits(value, kind) ? value : Number.NaN;
}

/** A share price is asked for shares, and for options to weigh their strike
 *  against; one typed before the grant changed to dollars of RSUs is left out. */
const priceApplies = (fields: Fields): boolean => fields.unit === "shares" || fields.vehicle === "options";

/** The last moment of a picked day, in the reader's own zone: an offer to be
 *  decided by a day can still be decided on it. */
function endOfDay(day: string): string {
  const at = fromDayKey(day);
  at.setHours(23, 59, 59, 0);
  return at.toISOString();
}

/** The offer a form sends, or null while a field cannot be read. Exported for
 *  the tests: what is sent is the contract. */
export function offerFrom(fields: Fields, card: ApplicationCard, offer: KeptOffer | null): OfferWrite | null {
  // A field left as it opened keeps the offer's own value: the form shows a
  // figure to four places and a deadline as a day in the reader's zone, and
  // saving another term must not round the one or move the other.
  const opened = offer ? fieldsOf(offer) : null;
  const terms = offer?.terms;
  const read = (text: string, was: string | undefined, value: number | null | undefined, kind: Kind = "money") =>
    opened && text === was ? (value ?? null) : figure(text, kind);
  const numbers = {
    base: read(fields.base, opened?.base, terms?.base),
    bonus: read(fields.bonus, opened?.bonus, terms?.bonus_pct, "bonus"),
    first: read(fields.signOn[0], opened?.signOn[0], terms?.sign_on[0]),
    second: read(fields.signOn[1], opened?.signOn[1], terms?.sign_on[1]),
    grant: read(fields.grant, opened?.grant, terms?.grant),
    strike: fields.vehicle === "options" ? read(fields.strike, opened?.strike, terms?.strike) : null,
    price: priceApplies(fields) ? read(fields.price, opened?.price, terms?.price) : null,
  };
  const vesting = fields.vesting.map((year, i) => read(year, opened?.vesting[i], terms?.vesting?.[i], "vesting"));
  if ([...Object.values(numbers), ...vesting].some((value) => Number.isNaN(value))) return null;
  if (!/^[A-Z]{3}$/.test(fields.currency.trim().toUpperCase())) return null;
  // Trailing empty years are not part of the schedule; none at all is none.
  let years = vesting.length;
  while (years > 0 && vesting[years - 1] == null) years -= 1;
  return {
    revision: offer?.revision ?? 0,
    terms: {
      company: card.company,
      listed: fields.listed,
      base: numbers.base,
      bonus_pct: numbers.bonus,
      vehicle: fields.vehicle,
      grant_unit: fields.unit,
      grant: numbers.grant,
      strike: numbers.strike,
      price: numbers.price,
      vesting: years ? vesting.slice(0, years) : null,
      sign_on: [numbers.first, numbers.second],
    },
    currency: fields.currency.trim().toUpperCase(),
    start_date: fields.start || null,
    expires_at: !fields.expires ? null : opened && fields.expires === opened.expires ? (offer?.expires_at ?? null) : endOfDay(fields.expires),
    notes: offer?.notes ?? null,
  };
}

export interface OfferDialogProps {
  card: ApplicationCard;
  /** The offer to change; null records a new one. */
  offer: KeptOffer | null;
  /** The countries of the person's places (`GET /api/offers`), which a new
   *  offer's currency starts from when the posting states none. */
  placeCountries: readonly string[];
  onCancel: () => void;
  /** Saves the offer. The form closes when the caller takes it away, and on
   *  `false` stays open with what was typed and says the save failed. */
  onSubmit: (offer: OfferWrite) => Promise<boolean>;
}

/** The terms of an offer, in one form: the cash, the equity and the dates.
 *  Every figure is optional; one left blank is not given, never zero. */
export function OfferDialog({ card, offer, placeCountries, onCancel, onSubmit }: OfferDialogProps) {
  const [now] = useState(() => new Date());
  const [opened] = useState<Fields>(() => fieldsOf(offer, startCurrency(card, placeCountries)));
  const [fields, setFields] = useState<Fields>(opened);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const open = useRef(true);
  useEffect(() => {
    // Set again on mount: StrictMode runs the cleanup once before the form is used.
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  const ids = { start: useId(), expires: useId(), vesting: useId(), invalid: useId() };
  const invalidId = (field: string) => `${ids.invalid}-${field}`;
  const title = offer ? offersDialogEdit() : offersDialogNew();
  const set = <K extends keyof Fields>(key: K, value: Fields[K]) => setFields((was) => ({ ...was, [key]: value }));

  const bad = (text: string, kind: Kind = "money") => tried && Number.isNaN(figure(text, kind));
  /** Why a figure is refused: too large for what it is, or not a number. */
  const why = (text: string, kind: Kind) => {
    const value = parseNumber(text);
    if (!Number.isFinite(value) || value < 0) return offersFigureInvalid();
    return offersFigureMost({ most: number(kind === "money" ? MOST.money - 1 : MOST[kind]) });
  };
  const invalid = (field: string, text: string, kind: Kind = "money") => (
    <p id={invalidId(field)} className="app-interview-error">{why(text, kind)}</p>
  );
  const badCurrency = tried && !/^[A-Z]{3}$/.test(fields.currency.trim().toUpperCase());

  // A form holding changes closes only by Cancel or Escape, never by a press
  // outside; while its save is on its way nothing closes it, so a failure is
  // said beside what was typed.
  const changed = JSON.stringify(fields) !== JSON.stringify(opened);
  const dismiss = () => {
    if (!saving) onCancel();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    setTried(true);
    const write = offerFrom(fields, card, offer);
    if (!write) return;
    setSaving(true);
    setFailed(false);
    const saved = await onSubmit(write);
    if (!open.current || saved) return;
    setSaving(false);
    setFailed(true);
  };

  const money = (key: "base" | "grant" | "price" | "strike" | "bonus", label: string) => {
    const kind: Kind = key === "bonus" ? "bonus" : "money";
    return (
    <div className="app-interview-field app-offer-field">
      <label htmlFor={`app-offer-${key}`}>{label}</label>
      <input
        id={`app-offer-${key}`}
        inputMode="decimal"
        value={fields[key]}
        aria-invalid={bad(fields[key], kind) || undefined}
        aria-describedby={bad(fields[key], kind) ? invalidId(key) : undefined}
        onChange={(event) => set(key, event.target.value)}
      />
      {bad(fields[key], kind) && invalid(key, fields[key], kind)}
    </div>
    );
  };

  return (
    <Dialog isOpen onClose={dismiss} closeOnScrim={!changed && !saving} label={title} width={560} className="app-overlay app-interview-dialog app-offer-dialog">
      <form className="ledger-form app-interview-form" onSubmit={(event) => void submit(event)} noValidate>
        <header className="app-interview-head">
          <h3>{title}</h3>
          <p className="app-interview-note">{offersDialogFor({ company: companyName(card.company), title: card.title })}</p>
        </header>

        <div className="app-interview-body app-offer-body">
          <div className="app-offer-row">
            <div className="app-interview-field app-offer-field app-offer-currency">
              <label htmlFor="app-offer-currency">{offersFieldCurrency()}</label>
              <input
                id="app-offer-currency"
                value={fields.currency}
                maxLength={3}
                autoCapitalize="characters"
                aria-invalid={badCurrency || undefined}
                onChange={(event) => set("currency", event.target.value)}
              />
              {badCurrency && <p className="app-interview-error" role="alert">{offersCurrencyInvalid()}</p>}
            </div>
            {money("base", offersFieldBase())}
            {money("bonus", offersFieldBonus())}
          </div>
          <div className="app-offer-row">
            {([0, 1] as const).map((year) => (
              <div key={year} className="app-interview-field app-offer-field">
                <label htmlFor={`app-offer-sign-on-${year}`}>{year === 0 ? offersFieldSignOnFirst() : offersFieldSignOnSecond()}</label>
                <input
                  id={`app-offer-sign-on-${year}`}
                  inputMode="decimal"
                  value={fields.signOn[year]}
                  aria-invalid={bad(fields.signOn[year]) || undefined}
                  aria-describedby={bad(fields.signOn[year]) ? invalidId(`sign-on-${year}`) : undefined}
                  onChange={(event) => {
                    const signOn: [string, string] = [...fields.signOn];
                    signOn[year] = event.target.value;
                    set("signOn", signOn);
                  }}
                />
                {bad(fields.signOn[year]) && invalid(`sign-on-${year}`, fields.signOn[year])}
              </div>
            ))}
          </div>

          <div className="app-offer-row">
            <div className="app-interview-field app-offer-field">
              <label htmlFor="app-offer-vehicle">{offersFieldVehicle()}</label>
              <Select
                id="app-offer-vehicle"
                label={offersFieldVehicle()}
                value={fields.vehicle}
                onChange={(value) => set("vehicle", value)}
                options={[
                  { value: "rsu", label: offersVehicleRsu() },
                  { value: "options", label: offersVehicleOptions() },
                ]}
              />
            </div>
            <div className="app-interview-field app-offer-field">
              <label htmlFor="app-offer-unit">{offersFieldUnit()}</label>
              <Select
                id="app-offer-unit"
                label={offersFieldUnit()}
                value={fields.unit}
                onChange={(value) => set("unit", value)}
                options={[
                  { value: "dollars", label: offersUnitMoney() },
                  { value: "shares", label: offersUnitShares() },
                ]}
              />
            </div>
            {money("grant", offersFieldGrant())}
          </div>
          <div className="app-offer-row">
            {fields.vehicle === "options" && money("strike", offersFieldStrike())}
            {priceApplies(fields) && money("price", offersFieldPrice())}
            <Switch className="app-offer-listed" checked={fields.listed} onChange={(checked) => set("listed", checked)}>
              {offersFieldListed()}
            </Switch>
          </div>
          <fieldset className="app-offer-vesting" aria-describedby={ids.vesting}>
            <legend id={ids.vesting} className="ledger-form-group-label">{offersFieldVesting()}</legend>
            <div className="app-offer-row">
              {YEARS.map((year) => (
                <input
                  key={year}
                  inputMode="decimal"
                  aria-label={offersFieldVestingYear({ year: year + 1 })}
                  value={fields.vesting[year]}
                  aria-invalid={bad(fields.vesting[year], "vesting") || undefined}
                  aria-describedby={bad(fields.vesting[year], "vesting") ? invalidId("vesting") : undefined}
                  onChange={(event) => {
                    const vesting: Fields["vesting"] = [...fields.vesting];
                    vesting[year] = event.target.value;
                    set("vesting", vesting);
                  }}
                />
              ))}
            </div>
            {(() => {
              const refused = fields.vesting.find((year) => bad(year, "vesting"));
              return refused !== undefined && invalid("vesting", refused, "vesting");
            })()}
          </fieldset>

          <div className="app-offer-row app-offer-days">
            <div className="app-offer-day">
              <DueField id={ids.start} day={fields.start} onDay={(day) => set("start", day)} now={now}
                        label={offersFieldStart()} none={offersDayNone()} />
            </div>
            <div className="app-offer-day">
              <DueField id={ids.expires} day={fields.expires} onDay={(day) => set("expires", day)} now={now}
                        label={offersFieldExpires()} none={offersDayNone()} />
            </div>
          </div>
        </div>

        <div className="app-interview-actions">
          {failed && <p className="app-interview-failed" role="alert">{offersSaveFailed()}</p>}
          <Button variant="ghost" onClick={dismiss} disabled={saving}>{offersCancel()}</Button>
          <Button variant="primary" type="submit" aria-disabled={saving || undefined} aria-busy={saving || undefined}>
            {offersSave()}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
