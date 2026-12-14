/* Offers: every offer the person holds, each read against its role's stated
   and estimated pay, and the writes on an application's own. One domain of
   the typed client; `index.ts` composes `api`. The Stock tab's calculator
   keeps its own offer through `profile.ts`; it is listed here too, with no
   role. Nothing here is sent anywhere but this computer's engine. */

import type { Schemas } from "./schemas";
import { deleteJSON, getJSON, patchJSON, postJSON, putJSON } from "./transport";

/** One kept offer, its terms and its comparison. */
export type KeptOffer = Schemas["OfferView"];
/** An offer read against its role: the offer by the year, and the stated and
 *  estimated evidence beside it, never mixed. */
export type OfferComparison = Schemas["OfferComparison"];
export type OfferMeasure = Schemas["Measure"];
export type OfferWrite = Schemas["ApplicationOfferWrite"];
export type OfferUpdate = Schemas["ApplicationOfferUpdate"];

const offerUrl = (jobId: number) => `/api/jobs/${jobId}/pursuit/offer`;

export const offersApi = {
  offers: (signal?: AbortSignal) => getJSON<Schemas["OffersResponse"]>("/api/offers", signal),
  /** Record the application's offer, or replace its terms; refused as
   *  `offer-moved` when it changed since `revision` was read. */
  writeOffer: (jobId: number, offer: OfferWrite) =>
    putJSON<Schemas["ApplicationOfferResponse"]>(offerUrl(jobId), offer),
  updateOffer: (jobId: number, change: OfferUpdate) =>
    patchJSON<Schemas["ApplicationOfferResponse"]>(offerUrl(jobId), change),
  removeOffer: (jobId: number, revision: number) =>
    deleteJSON<Schemas["ApplicationDeleted"]>(`${offerUrl(jobId)}?revision=${revision}`),
  /** Make the Stock tab's offer this application's. */
  attachOffer: (jobId: number, revision: number) =>
    postJSON<Schemas["ApplicationOfferResponse"]>(`${offerUrl(jobId)}/attach`, { revision }),
};
