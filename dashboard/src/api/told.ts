/* What the person told their assistants about themselves, each thing kept once
   for every role. One domain of the typed client. Every write on one entry
   answers with the whole list. */

import type { Schemas } from "./schemas";
import { deleteJSON, getJSON, patchJSON, putJSON } from "./transport";

/** `GET /api/told`: everything kept, the newest first, with what an assistant
 *  was asked to forget. */
export type ToldEverything = Schemas["ToldResponse"];
export type ToldItem = Schemas["ToldItem"];

export const toldApi = {
  told: (signal?: AbortSignal) => getJSON<ToldEverything>("/api/told", signal),
  /** The new words take the entry's place under a new id, and the old ones
   *  stay behind them. */
  correctTold: (id: number, words: string) => putJSON<ToldEverything>(`/api/told/${id}`, { words }),
  /** Pin an entry, or give back to assistants what one was asked to forget. */
  changeTold: (id: number, change: Schemas["ToldChange"]) => patchJSON<ToldEverything>(`/api/told/${id}`, change),
  /** Delete an entry for good, with its earlier wordings. */
  deleteTold: (id: number) => deleteJSON<ToldEverything>(`/api/told/${id}`),
  deleteEverythingTold: () => deleteJSON<Schemas["ToldDeleted"]>("/api/told"),
};
