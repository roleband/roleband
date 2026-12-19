import { lazy, Suspense, useState } from "react";
import { list } from "../copy/format";
import {
  shellFreshnessAria,
  shellFreshnessHeld,
  shellFreshnessLabel,
  shellFreshnessLoadingAria,
  shellFreshnessMarketTitle,
  shellFreshnessMore,
  shellFreshnessNever,
  shellFreshnessOff,
  shellFreshnessOffline,
  shellFreshnessOfflineAria,
  shellFreshnessOfflineTitle,
  shellFreshnessOldest,
  shellFreshnessWaiting,
} from "../copy/gen/shell";
import { useSyncStatus } from "../context/SyncState";
import { companyName, formatWhen, freshnessLabel } from "../format";
import {
  launcherNeedsAttention,
  launcherReasonProvider,
  launcherReasonProviderOff,
  launcherWaiting,
} from "../copy/gen/launcher-status";
import type { SystemStatus } from "../api";
import { launcherHoldText } from "./launcherStatus";
import { Button } from "../ui/Button";
import { ErrorBoundary } from "../ui/ErrorBoundary";

/* Lazy: the panel opens on demand, so its rows stay out of the startup chunk. */
const ScanStatePopover = lazy(() =>
  import("../features/sync/ScanStatePopover").then((m) => ({ default: m.ScanStatePopover })),
);

/** How many companies waiting for a full scan are named before the rest are
    counted: when every careers site holds scans, that is every company. */
const BEHIND_NAMED = 5;

/** The badge's words for a hold: a careers site holding scans is named for
    what it does to scans, held until it lets go or off until switched on. */
function holdWords(reason: string, kind: "attention" | "waiting"): { text: string; tone: string } {
  if (reason === "provider_backoff") return { text: shellFreshnessHeld(), tone: "unknown" };
  if (reason === "provider_paused" || reason === "provider_policy_denied") return { text: shellFreshnessOff(), tone: "stale" };
  return kind === "attention"
    ? { text: launcherNeedsAttention(), tone: "stale" }
    : { text: launcherWaiting(), tone: "unknown" };
}

/** The badge's words when every careers site holds automatic scans back. That
    is not a launcher hold: Scan now and the last scan stay, so the badge reads
    it from the scheduler, held while any site only asked to slow down. */
function sitesWords(held: SystemStatus["scheduler"]["held"]): { text: string; tone: string; line: string } {
  return held.some((row) => row.reason === "backoff")
    ? { text: shellFreshnessHeld(), tone: "unknown", line: launcherReasonProvider() }
    : { text: shellFreshnessOff(), tone: "stale", line: launcherReasonProviderOff() };
}

export function FreshnessBadge() {
  const { status, statusFailed } = useSyncStatus();
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);

  if (statusFailed && !status) {
    return (
      <span className="freshness-badge unknown" role="status" aria-label={shellFreshnessOfflineAria()} title={shellFreshnessOfflineTitle()}>
        <span className="dot" aria-hidden="true" />
        <span className="freshness-label">{shellFreshnessLabel()}</span>
        <strong>{shellFreshnessOffline()}</strong>
      </span>
    );
  }

  const freshness = freshnessLabel(status);
  const hold = status?.launcher?.status.hold;
  const sites = !hold && status?.scheduler.held_all ? sitesWords(status.scheduler.held) : null;
  const holding = hold ? holdWords(hold.reason, hold.kind) : sites;
  const text = holding ? holding.text : freshness.text;
  const tone = holding ? holding.tone : freshness.tone;
  // Closure eligibility (`overdue`) does not determine whether a board was
  // recently read. The tooltip lists only boards waiting for a full read.
  const behind = (status?.scheduler.unread ?? []).map((row) => companyName(row.company));
  const market = status?.wider_market;
  // While the badge shows the wider market, the tooltip says what it is first,
  // then the scan's own words, so they stay one hover away. The accessible
  // name is that whole tooltip: a screen reader hears what a hover shows.
  const marketShown = !holding && freshness.scan !== undefined;
  const named = behind.length > BEHIND_NAMED
    ? [...behind.slice(0, BEHIND_NAMED), shellFreshnessMore({ count: behind.length - BEHIND_NAMED })]
    : behind;
  const lines = [
    marketShown && market
      ? shellFreshnessMarketTitle({
        scan: market.waiting_for_power ? "paused" : "running",
        checked: market.checked,
        total: market.to_check,
        hiring: market.with_roles,
      })
      : null,
    marketShown ? freshness.scan : null,
    hold ? launcherHoldText(hold, status?.install) : sites ? sites.line : null,
    status?.last_success_at
      ? shellFreshnessOldest({ when: formatWhen(status.last_success_at) })
      : marketShown ? null : shellFreshnessNever(),
    behind.length > 0 ? shellFreshnessWaiting({ companies: list(named) }) : null,
  ].filter((line): line is string => Boolean(line));
  const title = lines.join(". ");

  const face = (
    <>
      <span className="dot" aria-hidden="true" />
      <span className="freshness-label">{shellFreshnessLabel()}</span>
      <strong>{text}</strong>
    </>
  );
  // The status stays the outer element, so its words are announced as they
  // change; the button inside opens the same words as a panel, with the
  // careers sites holding scans listed one row each: a hover alone hides them
  // from a click and a touch.
  return (
    <span className={`freshness-badge ${tone}`} role="status" aria-label={!status ? shellFreshnessLoadingAria() : marketShown ? title : shellFreshnessAria({ state: (!holding && freshness.age) || text })} title={status ? title : undefined}>
      {!status ? face : (
        <Button
          variant="ghost"
          size="sm"
          ref={setAnchor}
          className="ui-btn-bar"
          aria-label={shellFreshnessAria({ state: text })}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => setOpen((current) => !current)}
        >
          {face}
        </Button>
      )}
      {/* A panel that fails to load or draw leaves the badge and its
          tooltip as they were, rather than taking the shell down with it. */}
      {open && status && (
        <ErrorBoundary fallback={() => null}>
          <Suspense fallback={null}>
            <ScanStatePopover
              anchor={anchor}
              heading={text}
              lines={lines}
              held={status.scheduler.held ?? []}
              onClose={() => setOpen(false)}
            />
          </Suspense>
        </ErrorBoundary>
      )}
    </span>
  );
}
