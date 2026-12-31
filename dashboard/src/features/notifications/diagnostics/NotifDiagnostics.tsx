import { Button } from "../../../ui/Button";
import { useCallback, useState } from "react";
import { Notification } from "../../../api";
import { Icon } from "../../../ui";
import "./diagnostics.css";
import {
  notificationsNotifDiagnosticsCompaniesRead,
  notificationsNotifDiagnosticsCopyBlocked,
  notificationsNotifDiagnosticsDriftRecorded,
  notificationsNotifDiagnosticsReason,
  notificationsNotifDiagnosticsRunStartedTook,
  notificationsNotifDiagnosticsText,
  notificationsNotifDiagnosticsUnknownError,
  notificationsNotifDiagnosticsYourBrowserBlockedClipboardAccess,
} from "../../../copy/gen/notifications";
import { notificationText } from "../../../api/notificationText";
import { Content, Diagnostic } from "../../../ui/Content";

/**
 * Notification diagnostics: the expanded, copy-pasteable view of a problem event.
 *
 * The backend records which companies a run could not scan in full, each with
 * its reason and the run's own error text, in `notification.meta.diagnostics`.
 * The panel names only those companies; the copied text adds the run's id and
 * the raw errors for a report. Meta is untyped JSONB, so parsing is defensive:
 * a row written by an older build has no `problems`, and its sources with
 * errors or drift stand in for them, by slug and without a reason. Such a
 * row carries no count of companies scanned: its `sources_ok` counted a
 * company skipped without an error as fine, so it is not shown as one.
 */

export interface DriftRow {
  source: string;
  message: string;
  context: Record<string, unknown>;
}

export interface ProblemRow {
  source: string;
  name: string;
  /** A `problem_reason` code, or null on a row an older build wrote. */
  reason: string | null;
  errors: string[];
  drift: DriftRow[];
}

export interface Diagnostics {
  run_id: number | null;
  run_status: string | null;
  started_at: string | null;
  duration_seconds: number | null;
  /** Companies read and in the run; null when the row does not say. */
  companies: { read: number; total: number } | null;
  problems: ProblemRow[];
  /** The error of a step after the scan (`meta.failure`), its first line. */
  failure: string | null;
}

const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const str = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
const record = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

function parseDrift(raw: unknown): DriftRow[] {
  return (Array.isArray(raw) ? raw : []).filter(record).map((x) => ({
    source: str(x.source) ?? "unknown",
    message: str(x.message) ?? notificationsNotifDiagnosticsDriftRecorded(),
    context: record(x.context) ? x.context : {},
  }));
}

/** Drift alerts are `{adapter}:{company}`; the company is after the colon. */
const driftCompany = (row: DriftRow): string => row.source.split(":").pop() ?? row.source;

/** A row an older build wrote: its sources with errors or drift, by slug. */
function legacyProblems(d: Record<string, unknown>): ProblemRow[] {
  const drift = parseDrift(d.drift);
  return (Array.isArray(d.sources) ? d.sources : [])
    .filter(record)
    .filter((s) => (Array.isArray(s.errors) && s.errors.length > 0) || num(s.drift_count) > 0)
    .map((s) => {
      const source = str(s.source) ?? "unknown";
      return {
        source,
        name: source,
        reason: null,
        errors: (Array.isArray(s.errors) ? s.errors : []).map(String),
        drift: drift.filter((row) => driftCompany(row) === source),
      };
    });
}

/** Parse `meta.diagnostics`. Returns null when absent (healthy runs, rows without the block). */
export function parseDiagnostics(meta: Record<string, unknown> | null | undefined): Diagnostics | null {
  const raw = meta?.diagnostics;
  if (!record(raw)) return null;
  const d = raw;

  const problems: ProblemRow[] = Array.isArray(d.problems)
    ? d.problems.filter(record).map((p) => {
        const source = str(p.source) ?? "unknown";
        return {
          source,
          name: str(p.name) ?? source,
          reason: str(p.reason),
          errors: (Array.isArray(p.errors) ? p.errors : []).map((e) => (typeof e === "string" && e ? e : notificationsNotifDiagnosticsUnknownError())),
          drift: parseDrift(p.drift),
        };
      })
    : legacyProblems(d);

  const companies = record(d.companies) ? { read: num(d.companies.read), total: num(d.companies.total) } : null;

  return {
    run_id: typeof d.run_id === "number" ? d.run_id : null,
    run_status: str(d.run_status),
    started_at: str(d.started_at),
    duration_seconds: typeof d.duration_seconds === "number" ? d.duration_seconds : null,
    companies,
    problems,
    failure: str(meta?.failure),
  };
}

function fmtDuration(seconds: number | null): string {
  if (seconds === null) return "-";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return `${m}m ${s}s`;
}

function fmtContext(context: Record<string, unknown>): string {
  return Object.entries(context)
    .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" ");
}

/** The run's own text for one company: its errors, then its drift alerts with their context. */
function rawLines(p: ProblemRow): string[] {
  return [
    ...p.errors,
    ...p.drift.map((row) => {
      const ctx = fmtContext(row.context);
      return `${row.message}${ctx ? ` (${ctx})` : ""}`;
    }),
  ];
}

/** The short text: exactly what the collapsed row shows. */
export function notifSummaryText(n: Notification): string {
  const text = notificationText(n);
  const lines = [text.title];
  if (text.body) lines.push(text.body);
  lines.push(`${n.category} · ${n.priority} · ${n.created_at}`);
  return lines.join("\n");
}

/** The long text: summary, the run, and each company not scanned in full with
 *  the run's own error text, ready to paste into an issue. Companies that
 *  scanned cleanly are counted, never listed. */
export function notifDetailText(n: Notification): string {
  const d = parseDiagnostics(n.meta);
  const lines = [notifSummaryText(n)];
  if (!d) return lines.join("\n");

  // A row about steps that keep failing is about no one run.
  if (d.run_id !== null) {
    lines.push("");
    lines.push(
      notificationsNotifDiagnosticsRunStartedTook({ value: String(d.run_id), value2: String(d.run_status ?? "?"), value3: String(d.started_at ?? "?"), duration_seconds: String(fmtDuration(
        d.duration_seconds,
      )) }),
    );
  }
  if (d.failure) lines.push(d.failure);
  if (d.companies) lines.push(notificationsNotifDiagnosticsCompaniesRead(d.companies));
  for (const p of d.problems) {
    const who = p.name === p.source ? p.source : `${p.name} (${p.source})`;
    lines.push("", p.reason ? `${who}: ${notificationsNotifDiagnosticsReason({ reason: p.reason })}` : who);
    for (const line of rawLines(p)) lines.push(`  ${line}`);
  }
  return lines.join("\n");
}

/** `execCommand` fallback for non-secure origins, where navigator.clipboard is unavailable. */
function execCommandCopy(text: string): boolean {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  document.body.removeChild(ta);
  return ok;
}

export type CopyState = { key: string; ok: boolean } | null;

/**
 * Clipboard write with a transient confirmation.
 *
 * Reports failure rather than swallowing it: when the browser denies clipboard
 * access (permission blocked, non-secure origin, both paths dead) the button must
 * not claim "Copied" over a clipboard that never received the text.
 */
export function useCopy(): { copied: CopyState; copy: (key: string, text: string) => Promise<void> } {
  const [copied, setCopied] = useState<CopyState>(null);
  const copy = useCallback(async (key: string, text: string) => {
    let ok = true;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      ok = execCommandCopy(text);
    }
    setCopied({ key, ok });
    window.setTimeout(() => setCopied((c) => (c?.key === key ? null : c)), 1600);
  }, []);
  return { copied, copy };
}

export function CopyButton({
  label,
  text,
  copyKey,
  copied,
  onCopy,
}: {
  label: string;
  text: string;
  copyKey: string;
  copied: CopyState;
  onCopy: (key: string, text: string) => Promise<void>;
}) {
  const state = copied?.key === copyKey ? copied : null;
  const caption = state ? notificationsNotifDiagnosticsCopyBlocked({ choice: (state.ok) ? "yes" : "no" }) : label;
  return (
    <Button
      size="sm"
      className={`notif-clip-btn${state && !state.ok ? " failed" : ""}`}
      aria-label={label}
      title={state && !state.ok ? notificationsNotifDiagnosticsYourBrowserBlockedClipboardAccess() : label}
      onClick={(e) => {
        e.stopPropagation();
        void onCopy(copyKey, text);
      }}
    >
      <Icon name={state ? (state.ok ? "check" : "alertCircle") : "copy"} size={13} />
      <span>{caption}</span>
      {/* Announce the outcome; the icon swap alone is invisible to a screen reader. */}
      <span role="status" aria-live="polite" className="sr-only">
        {notificationsNotifDiagnosticsText({ choice: (state) ? (state.ok) ? "v1" : "v2" : "v3" })}
      </span>
    </Button>
  );
}

/** The expanded panel body: how many companies were scanned, then each one
 *  that wasn't scanned in full, by name, with why and the run's own text. */
export function NotifDiagnostics({ diag }: { diag: Diagnostics }) {
  return (
    <div className="notif-diag">
      {diag.failure && (
        <code className="notif-diag-ctx notif-diag-failure mono">
          <Diagnostic text={diag.failure} />
        </code>
      )}
      {diag.companies && diag.companies.total > 0 && (
        <p className="notif-diag-count">{notificationsNotifDiagnosticsCompaniesRead(diag.companies)}</p>
      )}
      {diag.problems.length > 0 && (
        <ul className="notif-diag-list">
          {diag.problems.map((p) => {
            const raw = rawLines(p);
            return (
              <li key={p.source} className={p.reason === "partial" ? "warn" : "bad"}>
                <Content text={p.name} className="notif-diag-source" />
                <span className="notif-diag-msg">
                  {p.reason && <span className="notif-diag-reason">{notificationsNotifDiagnosticsReason({ reason: p.reason })}</span>}
                  {raw.map((line, i) => (
                    <code key={i} className="notif-diag-ctx mono">
                      <Diagnostic text={line} />
                    </code>
                  ))}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
