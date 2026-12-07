import { useEffect, useState, useSyncExternalStore } from "react";
import { engineLocked, subscribeEngineLock } from "../api/localAuthentication";
import { useScreenKey } from "../routing/screen";
import { useToast } from "../ui";

/* A tab the engine no longer accepts, said once for the whole page. Every
 * screen reports its own failed read with a Try again that cannot succeed:
 * the key this tab holds is refused until the app opens the Radar again.
 * The message comes with the error copy, a chunk of its own so that table
 * stays out of the startup chunk. It is fetched when the page opens, not when
 * the tab locks: a tab locks when its engine changed, and an updated engine no
 * longer serves this page's chunks. Without it the notice is not raised, and
 * each screen still reports its own failure. A toast belongs to the screen
 * that raised it (ui/Toast), and the lock outlives any screen, so each screen
 * the reader enters while locked raises it again. */
export function EngineLockAlert() {
  const locked = useSyncExternalStore(subscribeEngineLock, engineLocked);
  const screen = useScreenKey();
  const { toast, dismiss } = useToast();
  const [message, setMessage] = useState<(() => string) | null>(null);

  useEffect(() => {
    let live = true;
    void import("../copy/gen/errors").then(({ errorEngineLocked }) => {
      if (live) setMessage(() => errorEngineLocked);
    }, () => {});
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (!locked || message === null) return;
    const id = toast({ key: "engine-locked", text: message(), tone: "error" });
    return () => dismiss(id);
  }, [locked, message, screen, toast, dismiss]);

  return null;
}
