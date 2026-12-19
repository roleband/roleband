import type { SystemStatus } from "../../api";
import { compare, timestamp } from "../../copy/format";
import { sharedCountCompany } from "../../copy/gen/shared";
import {
  scanStateHeldSites,
  scanStateOff,
  scanStatePanel,
  scanStateResumes,
  scanStateResumesLater,
} from "../../copy/gen/scan";
import { Content } from "../../ui/Content";
import { Popover } from "../../ui";
import "./ScanStatePopover.css";

type HeldSource = SystemStatus["scheduler"]["held"][number];

/** A source key as a name: "smartrecruiters_api" reads "Smartrecruiters api".
    It is the careers site's own name, so it is shown as content, never translated. */
const siteName = (provider: string): string => {
  const words = provider.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};

const heldText = (row: HeldSource): string => {
  if (row.reason !== "backoff") return scanStateOff();
  if (!row.until) return scanStateResumesLater();
  return scanStateResumes({ time: timestamp(new Date(row.until), { hour: "2-digit", minute: "2-digit", hour12: false }) });
};

/* What the top bar's scan state means, opened from it: the state, the lines
   that explain it, and the careers sites holding scans back, one row per site
   with how many companies wait on it. A site holds every company behind it
   alike, so the companies are counted, never listed. */
export function ScanStatePopover({
  anchor,
  heading,
  lines,
  held,
  onClose,
}: {
  anchor: HTMLElement | null;
  heading: string;
  lines: string[];
  held: HeldSource[];
  onClose: () => void;
}) {
  const sites = [...held].sort((a, b) => b.companies - a.companies || compare(a.provider, b.provider));
  return (
    <Popover isOpen onClose={onClose} anchor={anchor} align="end" label={scanStatePanel()} className="scan-state-popover app-overlay">
      <h3>{heading}</h3>
      {lines.map((line) => <p key={line}>{line}</p>)}
      {sites.length > 0 && (
        <ul className="scan-state-sites" aria-label={scanStateHeldSites()}>
          {sites.map((row) => (
            <li key={row.provider}>
              <Content text={siteName(row.provider)} className="scan-state-site" />
              <span className={`scan-state-hold ${row.reason === "backoff" ? "held" : "off"}`}>{heldText(row)}</span>
              <span className="scan-state-count">{sharedCountCompany({ count: row.companies })}</span>
            </li>
          ))}
        </ul>
      )}
    </Popover>
  );
}
