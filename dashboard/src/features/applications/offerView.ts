/* What the Offer block says about one offer: its figures, and each piece of
 * evidence as the engine compared it (`user_profile/offer_compare.py`). Pure,
 * so the wording each comparison status gets is unit-tested. The stated and
 * the estimated evidence are read apart and never combined. */

import type { KeptOffer, OfferComparison, OfferMeasure } from "../../api";
import { companyName } from "../../format";
import { fmtMoney } from "../../money";
import { number } from "../../copy/format";
import {
  offersEquityMissing,
  offersEstimatedBorrowed,
  offersEstimatedCurrency,
  offersEstimatedNone,
  offersEstimatedUnplaced,
  offersExpired,
  offersExpiresIn,
  offersMiddle,
  offersNoRole,
  offersPosition,
  offersStatedBasis,
  offersStatedCurrency,
  offersStatedMissing,
  offersStatedNone,
  offersStatedPeriod,
  offersStockOffer,
  offersCompareRole,
} from "../../copy/gen/offers";

type Stated = OfferComparison["stated"];
type Estimated = OfferComparison["estimated"];

/** A figure in the offer's currency, or null for one it does not state. */
export const offerMoney = (amount: number | null | undefined, currency: string): string | null =>
  amount == null ? null : fmtMoney(amount, currency);

/** The column head of an offer: its company, or the Stock tab's own. */
export const offerName = (offer: KeptOffer): string =>
  offer.role ? companyName(offer.role.company) : offersStockOffer();

/** An offer in the compare menu: its company and role, so two applications
 *  at one company stay apart. */
export const offerChoice = (offer: KeptOffer): string =>
  offer.role ? offersCompareRole({ company: companyName(offer.role.company), title: offer.role.title }) : offersStockOffer();

/** Why the stated range is not compared, or null when it is or when there
 *  is nothing to say: a posting not read yet shows no range and no line. */
export function statedWhy(stated: Stated, offerCurrency: string): string | null {
  switch (stated.status) {
    case "compared":
    case "not_read":
      return null;
    case "no_role":
      return offersNoRole();
    case "not_stated":
      return offersStatedNone();
    case "currency_differs":
      return offersStatedCurrency({ currency: stated.currency ?? "", offer: offerCurrency });
    case "period_differs":
      return offersStatedPeriod();
    case "basis_unclear":
      return offersStatedBasis();
    case "offer_figure_missing":
      return offersStatedMissing({ figure: statedFigure(stated) });
  }
}

/** The offer's figure a stated band reads: its base, its total, or its base
 *  and bonus for a band the posting calls on-target earnings. */
export const statedFigure = (stated: Stated): OfferMeasure["figure"] =>
  stated.measure?.figure ?? (stated.basis === "total" ? "total" : "base");

/** Why the estimate is not compared, or null when it is. An offer missing
 *  a figure is told the one it lacks: its base, or the parts of its total. */
export function estimatedWhy(estimated: Estimated, offer: KeptOffer): string | null {
  const offerCurrency = offer.currency;
  switch (estimated.status) {
    case "compared":
      return null;
    case "no_role":
      return offersNoRole();
    case "no_estimate":
      return offersEstimatedNone();
    case "level_unplaced":
      return offersEstimatedUnplaced();
    case "family_borrowed":
      return offersEstimatedBorrowed();
    case "currency_differs":
      return offersEstimatedCurrency({ currency: estimated.currency ?? "", offer: offerCurrency });
    case "offer_figure_missing":
      return offersStatedMissing({ figure: offer.comparison.offer?.base == null ? "base" : "total" });
  }
}

/** A range in its own currency: "$150,000–$190,000", or its one end. */
export function rangeText(measure: OfferMeasure, currency: string): string {
  const low = offerMoney(measure.low, currency);
  const high = offerMoney(measure.high, currency);
  if (low && high && measure.low !== measure.high) return `${low}–${high}`;
  return low ?? high ?? offerMoney(measure.middle, currency) ?? "";
}

/** Where the offer falls against a range and how far from its middle, or
 *  null while it is not placed. */
export function placement(measure: OfferMeasure, currency: string): string | null {
  if (measure.position == null) return null;
  // A range with one edge has no middle to measure from: where the offer falls is all.
  if (measure.difference == null) return offersPosition({ position: measure.position });
  const gap = Math.round(measure.difference);
  const direction = gap > 0 ? "over" : gap < 0 ? "under" : "at";
  return `${offersPosition({ position: measure.position })} · ${offersMiddle({
    direction,
    amount: fmtMoney(Math.abs(gap), currency),
  })}`;
}

/** The equity line's note: what it lacks. A price per share is asked for in
 *  the offer's currency, the only one a typed price values shares in. */
export const equityMissing = (
  what: NonNullable<OfferComparison["offer"]>["equity_missing"], currency: string,
): string | null => (what ? offersEquityMissing({ what, currency }) : null);

/** The bonus as a percent of base, as the person entered it. Two decimals
 *  would round a share under a hundredth of a percent to 0, so one that small
 *  keeps its own digits. */
export const bonusPct = (offer: KeptOffer): string | null => {
  const pct = offer.terms?.bonus_pct;
  if (pct == null) return null;
  return number(pct, pct > 0 && pct < 0.01 ? { maximumSignificantDigits: 2 } : { maximumFractionDigits: 2 });
};

const DAY = 24 * 60 * 60 * 1000;

/** How long an offer has left, said as the bell says it: whole days, within
 *  a day, or expired. */
export function deadlineLeft(expiresAt: string, now: Date): string {
  const left = new Date(expiresAt).getTime() - now.getTime();
  if (left <= 0) return offersExpired();
  return offersExpiresIn({ days: Math.floor(left / DAY) });
}
