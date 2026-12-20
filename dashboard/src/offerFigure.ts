import { parseNumber } from "./copy/format";

/** The bounds the engine holds an offer's figures to (`OfferTerms` in
 *  `tracker/user_profile/offer.py`): money and share counts below the money
 *  bound, a bonus up to that percent of base, one year's vesting up to that
 *  percent. `pipelineRules.test.ts` keeps the two sides equal. */
export const OFFER_MOST = { money: 1e13, bonus: 1000, vesting: 100 } as const;
export type FigureKind = keyof typeof OFFER_MOST;

/** Whether a number of 0 or more is one the engine keeps for `kind`. */
export const fitsOffer = (value: number, kind: FigureKind): boolean =>
  kind === "money" ? value < OFFER_MOST.money : value <= OFFER_MOST[kind];

/** A typed figure: null when blank, NaN when it is not a number of 0 or more
 *  that the offer holds. */
export function offerFigure(text: string, kind: FigureKind = "money"): number | null {
  if (!text.trim()) return null;
  const value = parseNumber(text);
  return Number.isFinite(value) && value >= 0 && fitsOffer(value, kind) ? value : Number.NaN;
}
