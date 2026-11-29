/* Formatting implementation. Public API: ../format.ts. Its own module, apart
   from display.ts, because the app shell loads display.ts and only lazy
   screens call this. */
import {relative} from "./display";

/** `relative` for an ISO time against a clock: "3 hours ago" for the past,
 *  "in 2 days" for the future. A list passes one `now` to every row so the
 *  rows agree with each other. */
export const ago = (iso: string, now: Date | number = Date.now()): string =>
  relative((new Date(iso).getTime() - new Date(now).getTime()) / 1000);
