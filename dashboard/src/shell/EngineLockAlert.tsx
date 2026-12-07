import { useEffect, useSyncExternalStore } from "react";
import { engineLocked, subscribeEngineLock } from "../api/localAuthentication";
import { useScreenKey } from "../routing/screen";
import { useToast } from "../ui";

/* A tab the engine no longer accepts, said once for the whole page. Every
 * screen reports its own failed read with a Try again that cannot succeed:
 * the key this tab holds is refused until the app opens the Radar again.
 * The message is fetched with the error copy only when a tab locks, so that
 * table stays out of the startup chunk. A toast belongs to the screen that
 * raised it (ui/Toast), and the lock outlives any screen, so each screen the
 * reader enters while locked raises it again. */
export function EngineLockAlert() {
  const locked = useSyncExternalStore(subscribeEngineLock, engineLocked);
  const screen = useScreenKey();
  const { toast, dismiss } = useToast();

  useEffect(() => {
    if (!locked) return;
    let id: string | null = null;
    let live = true;
    void import("../copy/gen/errors").then(({ errorEngineLocked }) => {
      if (live) id = toast({ key: "engine-locked", text: errorEngineLocked(), tone: "error" });
    });
    return () => {
      live = false;
      if (id !== null) dismiss(id);
    };
  }, [locked, screen, toast, dismiss]);

  return null;
}
