/* Money in its stated currency; comp precision remains the existing contract. */
import { compactMoney, money, number } from "./copy/format";
export function fmtComp(n: number | null | undefined): string { return n == null ? "—" : compactMoney(n); }
export function fmtRange(low: number | null, high: number | null, median: number | null): string {
  if (low != null && high != null) return `${fmtComp(low)}–${fmtComp(high)}`;
  if (median != null) return fmtComp(median);
  return "—";
}
export const fmtCompIn = (amount: number, currency: string): string => compactMoney(amount, currency);
export function fmtMoney(amount: number, currency: string): string {
  try { return money(amount,currency); }
  catch { return `${number(amount)} ${currency}`; }
}

/** Every region the app ships writes pay in one of these (locales.json). */
export const PAY_CURRENCIES: readonly string[] = ["USD", "CAD", "GBP", "EUR", "CHF", "AUD", "SGD", "INR", "JPY", "CNY", "KRW", "MXN", "ARS", "COP"];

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

/** The currency a new pay floor or offer starts in: that of the first chosen
    place inside a country the menu has a currency for, walking up from a metro
    or city to its country. USD when none is. */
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
