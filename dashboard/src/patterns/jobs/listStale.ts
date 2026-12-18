import { createContext } from "react";

/** Whether a list's rows answer inputs that have since changed, drawn only
 *  until the new answer comes. Such a row is inert: an act on it would land
 *  on a list about to be replaced. */
export const ListStale = createContext(false);
