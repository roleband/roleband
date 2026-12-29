import { useCallback, useState } from "react";
import { useVisibleInterval } from "./useVisibleInterval";

const localDay = () => new Date().toDateString();

/** Draws the caller again once the reader's local day has changed, for a
 *  screen whose words name days (Today, Tomorrow, overdue) and that nothing
 *  else may draw for hours. The day is looked at every minute the page is
 *  visible, and at once when it is shown again: a timer set for midnight would
 *  sleep with the computer and ring late. */
export function useDayTurn(): void {
  const [, setDay] = useState(localDay);
  const look = useCallback(() => setDay(localDay()), []);
  useVisibleInterval(look, 60_000, { leading: false });
}
