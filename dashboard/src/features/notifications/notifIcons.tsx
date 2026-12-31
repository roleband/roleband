import {
  shellNotifChanged,
  shellNotifClosed,
  shellNotifCoverage,
  shellNotifDigest,
  shellNotifLongOpen,
  shellNotifOther,
  shellNotifPayDown,
  shellNotifPayUp,
  shellNotifPicksStalled,
  shellNotifReminder,
  shellNotifReposted,
  shellNotifSavedListed,
  shellNotifScanFailed,
  shellNotifScanProblems,
  shellNotifScanStopped,
  shellNotifScanUnfinished,
  shellNotifScanning,
  shellNotifStepsFailing,
  shellNotifTopPick,
} from "../../copy/gen/shell";
import type { Notification } from "../../api/shell";
import { Icon } from "../../ui";
import type { IconName } from "../../ui/Icon";

/**
 * Single source of truth for notification category -> icon + accessible label.
 * Labels are getters over the copy catalog, so a language switch reaches them.
 * Shared by the header bell dropdown and the full /notifications route so the
 * two surfaces never drift. Icon *shape* encodes what happened; priority tint
 * (applied via CSS on the row) encodes urgency.
 */
export const NOTIF_ICON: Record<string, { icon: IconName; label: string }> = {
  // Discovery + follow-ups: the two channels that carry the feed.
  daily_digest: { icon: "sparkle", get label() { return shellNotifDigest(); } },
  pursuit_due: { icon: "clock", get label() { return shellNotifReminder(); } },
  // Tracked-role events. Every one of these concerns a saved or pursued role;
  // the backend writes no variant for untracked roles.
  saved_update: { icon: "star", get label() { return shellNotifSavedListed(); } },
  comp_up: { icon: "trendUp", get label() { return shellNotifPayUp(); } },
  comp_down: { icon: "trendDown", get label() { return shellNotifPayDown(); } },
  repost: { icon: "refresh", get label() { return shellNotifReposted(); } },
  long_open_update: { icon: "gem", get label() { return shellNotifLongOpen(); } },
  changed: { icon: "edit", get label() { return shellNotifChanged(); } },
  closed: { icon: "xCircle", get label() { return shellNotifClosed(); } },
  // Operations. `sync_started` is transient -- it carries live progress and is
  // deleted when the run ends -- and a clean run writes nothing at all.
  sync_started: { icon: "activity", get label() { return shellNotifScanning(); } },
  sync_warning: { icon: "alertCircle", get label() { return shellNotifScanProblems(); } },
  // A scan that ran out of RoleBand's own time before some companies, with
  // nothing wrong at any of them: its own category, never a problem.
  sync_unfinished: { icon: "pause", get label() { return shellNotifScanUnfinished(); } },
  sync_failed: { icon: "errorOctagon", get label() { return shellNotifScanFailed(); } },
  // A company you follow that RoleBand can't scan cleanly right now.
  coverage: { icon: "eyeOff", get label() { return shellNotifCoverage(); } },
  // A step after the scans that has kept failing, so part of the radar is old.
  steps_failing: { icon: "circleDashed", get label() { return shellNotifStepsFailing(); } },
  // Top picks: a role the person's assistant picked, with the rail item's
  // mark, and the checks that read new roles falling behind.
  top_pick: { icon: "crosshair", get label() { return shellNotifTopPick(); } },
  picks_stalled: { icon: "calendarClock", get label() { return shellNotifPicksStalled(); } },
};

const TOP_PICKS = "/top-picks";

/** Where a notification opens: its role, a screen, or nowhere (a run or
 *  health note, whose row reveals its diagnostics instead).
 *
 *  A top pick opens its posting in full, over Top picks (`openJob`'s `over`),
 *  so closing the posting lands where the pick's reasons are. A pick whose
 *  posting is gone, and a note that the checks fell behind, name no posting
 *  and open Top picks itself. Every other notification opens its role, if it
 *  has one, over the page the reader is on. */
export type NotifOpens =
  | { kind: "role"; jobId: number; company: string | null; over?: string }
  | { kind: "screen"; path: string };

const ROLE_OVER: Record<string, string> = { top_pick: TOP_PICKS };
const SCREEN: Record<string, string> = { top_pick: TOP_PICKS, picks_stalled: TOP_PICKS };

export function notifOpens(n: Pick<Notification, "category" | "job_id" | "company">): NotifOpens | null {
  if (n.job_id) return { kind: "role", jobId: n.job_id, company: n.company, over: ROLE_OVER[n.category] };
  const path = SCREEN[n.category];
  return path ? { kind: "screen", path } : null;
}

export function notifIconMeta(category: string, meta: Record<string, unknown> = {}): { icon: IconName; label: string } {
  const found = NOTIF_ICON[category] ?? { icon: "bell", label: shellNotifOther() };
  // A scan the person stopped is filed with the unfinished or problem scans
  // (meta.stopped_by_user), but it neither ran out of time nor finished.
  return meta.stopped_by_user === true ? { icon: found.icon, label: shellNotifScanStopped() } : found;
}

export function NotifIcon({ category, meta }: { category: string; meta?: Record<string, unknown> }) {
  const { icon, label } = notifIconMeta(category, meta);
  return (
    <span className="notif-icon" role="img" aria-label={label} title={label}>
      <Icon name={icon} size={15} />
    </span>
  );
}

export function notifStateClass(meta: Record<string, unknown>): string {
  const state = meta.sync_state;
  return typeof state === "string" ? `state-${state}` : "";
}
