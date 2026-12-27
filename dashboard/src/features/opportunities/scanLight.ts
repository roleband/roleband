import { useEffect, useMemo, useRef, useState } from "react";
import { clip, GREETS, still, walk, type LightScene } from "../../ui/lightScenes";
import type { FirstScan } from "./firstScan";

/* What the light does while the board waits for its first roles. Each movement stands for something
 * the scan did: he wakes when it starts, walks on when more companies are read, and sleeps while it
 * is held. Between those he stands with the lantern lit, so a long scan is not a loop at the corner
 * of the eye. */

type Phase = FirstScan["phase"];

/** At most this often does he walk on, however fast companies are read. */
const WALK_EVERY_MS = 8_000;
/** Where he walks to next, in squares from the middle of his stage. */
export const SPOTS = [14, -10, 6, -16, 12, 0];
const SHINES_MS = 1_200;

const lit = (column: number) => ({ rest: [still("look", column)], still: still("look", column) });

/** He walks to a spot, opens the lantern's light over it, and closes it again. */
const walkTo = (spot: number): LightScene => (column) => {
  const opens = clip("shine", spot);
  const open = { ...opens[opens.length - 1], ms: SHINES_MS };
  return { opening: [...walk(column, spot), ...opens, open, ...[...opens].reverse()], ...lit(spot) };
};

/** `from` is the phase before this one while the board was open, or null. */
function scanScene(phase: Phase, from: Phase | null, walks: number): LightScene {
  switch (phase) {
    case "running":
      if (walks > 0) return walkTo(SPOTS[(walks - 1) % SPOTS.length]);
      return (column) => ({ opening: clip(from === "held" ? "wake" : "look", column), ...lit(column) });
    case "starting":
      return (column) => ({
        opening: from === null || from === "held" ? clip("wake", column) : [],
        rest: clip("calm", column),
        still: still("calm", column),
      });
    case "held":
      return (column) => ({
        opening: from === null ? [] : clip("settle", column),
        rest: clip("asleep", column),
        still: still("asleep", column),
      });
    case "stopped":
      return (column) => ({ opening: [], rest: [still("needs-you", column)], still: still("needs-you", column) });
    default:
      return GREETS;
  }
}

/** The scene for where the scan stands now. */
export function useScanLight(scan: FirstScan | null): LightScene {
  const phase = scan?.phase ?? null;
  const read = scan?.phase === "running" ? scan.count?.read ?? null : null;
  const [now, setNow] = useState<{ phase: Phase | null; from: Phase | null }>({ phase, from: null });
  if (now.phase !== phase) setNow({ phase, from: now.phase });
  const [walks, setWalks] = useState(0);
  const last = useRef<{ read: number; at: number } | null>(null);
  useEffect(() => {
    if (read === null) {
      last.current = null;
      setWalks(0);
      return;
    }
    const at = Date.now();
    if (last.current === null) {
      last.current = { read, at };
    } else if (read > last.current.read && at - last.current.at >= WALK_EVERY_MS) {
      last.current = { read, at };
      setWalks((count) => count + 1);
    }
  }, [read]);
  return useMemo(() => scanScene(now.phase ?? "none", now.from, walks), [now, walks]);
}
