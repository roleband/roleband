/* Formatting implementation. Public API: ../format.ts. */
import {regionTag} from "../runtime";
import {number} from "./basic";
import {intl, mark} from "./core";



/** Compact comp keeps its existing K/M units and precision; digits and
 * currency placement follow the region. No conversion or annualization.
 * Under a thousand it is a rate, written as posted: whole, or with both cents. */
export function compactMoney(amount: number, currency = "USD"): string {
  // A figure that rounds to a thousand thousands reads in millions, never "$1,000K".
  const divisor = amount >= 999_500 ? 1_000_000 : amount >= 1000 ? 1000 : 1;
  const value = divisor === 1000 ? Math.round(amount / divisor) : divisor === 1_000_000 ? Number((amount / divisor).toFixed(2)) : amount;
  const digits = divisor === 1000 || Number.isInteger(value) ? 0 : 2;
  const suffix = divisor === 1_000_000 ? "M" : divisor === 1000 ? "K" : "";
  try {
    const parts = intl(Intl.NumberFormat, regionTag(), { style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits }).formatToParts(value);
    let lastNumber = -1;
    parts.forEach((p,i) => { if (["integer","group","decimal","fraction"].includes(p.type)) lastNumber=i; });
    return mark(parts.map((p,i) => p.value + (i === lastNumber ? suffix : "")).join(""));
  } catch { return mark(`${number(value,{maximumFractionDigits:digits})}${suffix} ${currency}`); }
}
