import { useEffect, useState } from "react";
import { api, type AgentAccessState } from "../../api";
import { picksHost } from "../../copy/gen/picks";
import { sharedHandOffCopy, sharedHandOffOpen, sharedHandOffSay } from "../../copy/gen/shared";
import { CopyField, Icon } from "../../ui";
import { buttonClasses } from "../../ui/Button";
import { isHost, type Host } from "./AssistantInvite";
import "./handOff.css";

/* Handing one piece of work to the person's assistant: a button for each
   assistant they connected, which opens it with the sentence typed in, over
   the sentence itself to copy for any other. The person sends it: neither way
   starts anything by itself. */

/** What the engine said about the person's assistants. */
export interface Assistants {
  /** One can take the hand-off, none is set up, or the engine could not be asked. */
  ready: "ready" | "none" | "unknown";
  /** The connected assistants a link can open. */
  hosts: Host[];
  /** An assistant can take the hand-off, and the person's settings let every
   *  one that can put a file on a role. */
  adds: boolean;
}

/** An outdated connection still answers, so it still takes the work. */
const answers = (app: AgentAccessState["apps"][number]) =>
  app.app === "other" ? app.last_call_at != null : app.connection === "connected" || app.connection === "outdated";

/** The engine takes an assistant's CV while the role's progress may be changed
 *  and both the background and the pipeline are shared with an assistant, by
 *  the choices for all apps and by the app's own. A choice left out is open. */
const NEEDS = ["candidate", "private_pursuit"] as const;
const mayAdd = (choices: { categories: Partial<Record<string, string>>; groups: Partial<Record<string, string>> }, open: string) =>
  choices.groups.tracking_progress !== "off" && NEEDS.every((name) => (choices.categories[name] ?? open) === open);

function assistantsOf(state: AgentAccessState): Assistants {
  const taking = state.enabled ? state.apps.filter(answers) : [];
  return {
    ready: taking.length > 0 ? "ready" : "none",
    hosts: taking.map((app) => app.app).filter(isHost),
    adds: taking.length > 0 && state.allow_writes && mayAdd(state, "any_model") && taking.every((app) => mayAdd(app, "shared")),
  };
}

const UNKNOWN: Assistants = { ready: "unknown", hosts: [], adds: true };

/** The person's assistants, asked for while `asked`; null until the engine answers. */
export function useAssistants(asked: boolean): Assistants | null {
  const [assistants, setAssistants] = useState<Assistants | null>(null);
  useEffect(() => {
    if (!asked) return;
    let live = true;
    setAssistants(null);
    api.agentAccess().then(
      (state) => { if (live) setAssistants(assistantsOf(state)); },
      () => { if (live) setAssistants(UNKNOWN); },
    );
    return () => { live = false; };
  }, [asked]);
  return assistants;
}

/** The most of a posting's words one sentence carries. */
const LONGEST = 120;
/** Characters nobody sees, among them the marks that turn text around. The
 *  joiners and the emoji's variation marks stay: words are spelled with them. */
const UNSEEN = /[^\P{Default_Ignorable_Code_Point}\u200c-\u200d\ufe0e-\ufe0f]/gu;
/** Line breaks and control characters. */
const BREAKS = /[\s\p{Cc}]+/gu;
/** Double quote marks, and the marks that look like one. */
const QUOTES = /["\u201c-\u201f\u2033\uff02«»「」『』]/g;

/** A posting's own words (its title, its company) as the hand-off's sentence
 *  names them. The assistant reads that sentence as the person's, and the
 *  posting's author wrote these: on one line, no longer than a name, and with
 *  no quote mark that would end the ones around them. */
export function inSentence(words: string): string {
  const line = words.replace(UNSEEN, "").replace(BREAKS, " ").replace(QUOTES, "'").trim();
  const letters = [...line];
  return letters.length > LONGEST ? `${letters.slice(0, LONGEST - 1).join("").trimEnd()}…` : line;
}

/** The address that opens an assistant on this computer with `sentence` typed
 *  in. Where the app is not there to take it, a browser does nothing or says
 *  so, and the sentence to copy stands under the button. */
function handOffLink(host: Host, sentence: string): string {
  const typed = encodeURIComponent(sentence);
  return host === "claude-code" ? `claude-cli://open?q=${typed}` : `codex://new?prompt=${typed}`;
}

export function HandOff({ sentence, hosts, aside = false, onStart }: {
  sentence: string;
  hosts: readonly Host[];
  /** The hand-off stands beside another control that is the one to press, so
   *  none of its buttons is filled. */
  aside?: boolean;
  /** The person took the sentence to their assistant, by either way. */
  onStart?: () => void;
}) {
  return (
    <>
      {hosts.length > 0 && (
        <div className="hand-off-open">
          {hosts.map((host, index) => (
            <a key={host} className={buttonClasses(index === 0 && !aside ? "primary" : "ghost", "md")} href={handOffLink(host, sentence)} onClick={onStart}>
              {sharedHandOffOpen({ app: picksHost({ host }) })} <Icon name="external" size={15} />
            </a>
          ))}
        </div>
      )}
      <p>{hosts.length > 0 ? sharedHandOffCopy() : sharedHandOffSay()}</p>
      <CopyField text={sentence} onCopy={onStart} />
    </>
  );
}
