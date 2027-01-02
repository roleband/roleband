import { useEffect, useState, type ReactNode } from "react";
// Terminal's glyph is imported here, not added to ui/Icon: Icon ships in the
// app's startup bundle, and this glyph shows only on the setup screens.
import { SquareTerminal } from "lucide-react";
import { aiAccessDialogTuningTheRadar, aiAssistantsCardAllowAssistantAppsToConnect } from "../../copy/gen/ai";
import {
  picksHost,
  picksOnboardBack,
  picksOnboardInHost,
  picksOnboardInTerminal,
  picksOnboardInTerminalHost,
  picksOnboardSay,
  picksOnboardTerminal,
  picksOnboardTerminalHost,
  picksOnboardWaiting,
  picksOnboardWorksWith,
} from "../../copy/gen/picks";
import { api, type AgentAccessState } from "../../api";
import { errorText } from "../../api/errorText";
import { AssistantMark, Button, CopyField, Select, Switch, useToast } from "../../ui";
import "./assistantInvite.css";

/* The parts of an onboarding that hands its setup to the person's assistant
   (patterns/onboarding): the sentence to say in it, the line that waits for
   it, the Terminal way for a person who would rather run the command, the
   switch that lets assistant apps connect, and the picture's field of dots
   with its arrow. Top picks and first setup draw them alike; each screen
   brings its own sentence and its own line under the switch. */

type App = AgentAccessState["apps"][number];
/** The assistants `roleband connect` sets up. */
export type Host = AgentAccessState["connect"][number]["host"];

const HOSTS: readonly Host[] = ["claude-code", "codex"];

export function isHost(app: string | null | undefined): app is Host {
  return HOSTS.some((host) => host === app);
}

/** The assistants whose own files say they are connected, in the order
 *  Settings lists them. The files are all it reads: a host stays installed while
 *  assistant apps may not connect, so this is no answer to whether one can. */
function connectedHosts(access: AgentAccessState | null): Host[] {
  return HOSTS.filter((host) => access?.apps.some((app: App) => app.app === host && app.connection === "connected"));
}

/** The command an assistant runs to connect itself, as the engine serves it:
 *  on a Mac by its full path, which works before connecting has put it on
 *  PATH. The bare name stands in until access is read. */
export function connectSelf(access: AgentAccessState | null): string {
  return access?.connect_self ?? /* not copy */ "roleband connect --apply";
}

/** A setup conversation saves through changes in the "Tuning the radar"
 *  group: the engine refuses them unless assistant apps may connect, may make
 *  changes, and that group is on (a group left out is on). */
export function setupRefused(access: AgentAccessState): boolean {
  return !access.enabled || !access.allow_writes || access.groups.tuning_radar === "off";
}

/** Lets assistant apps connect and make the setup's changes, as Settings › AI
 *  saves it. On a connection that makes no changes, the engine turns on only
 *  the group named; every other kind of change stays off. */
export function allowSetup(access: Pick<AgentAccessState, "enabled">): Promise<AgentAccessState> {
  const tuning = () => api.patchAgentAccess({ groups: { tuning_radar: "on" } });
  return access.enabled
    ? tuning()
    : api.setAgentAccess({ enabled: true, allow_writes: true })
      .then((opened) => (opened.groups.tuning_radar === "off" ? tuning() : opened));
}

/** Which switch refuses the setup's saves: Settings › AI's own while
 *  assistant apps may not connect, else its "Tuning the radar" change. */
export type AccessKind = "connect" | "tuning";

/** Takes back what `allowSetup` gave under the same switch: assistant apps
 *  may no longer connect, as Settings › AI's switch turns them off, or the
 *  "Tuning the radar" changes are off again. */
function refuseSetup(kind: AccessKind): Promise<AgentAccessState> {
  return kind === "connect"
    ? api.setAgentAccess({ enabled: false, allow_writes: false })
    : api.patchAgentAccess({ groups: { tuning_radar: "off" } });
}

/** Where the tab keeps the name the access switch was shown under, so a
 *  reload shows the same switch. In sessionStorage, like setup's own draft:
 *  it lasts as long as the tab. */
const SHOWN_KEY = "roleband.setup-access-switch";

function tabStorage(): Storage | null {
  try {
    // Reading the property itself throws when site data is blocked.
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

function shownBefore(): AccessKind | null {
  try {
    const kind = tabStorage()?.getItem(SHOWN_KEY);
    return kind === "connect" || kind === "tuning" ? kind : null;
  } catch {
    return null;
  }
}

/** Which switch to show for `access`, given the one shown before in this tab.
 *  While assistant apps may not connect it can only be Settings › AI's own
 *  switch, and while they may but the setup's changes are refused, only
 *  "Tuning the radar". Once everything is allowed it keeps the name it was
 *  shown under, so the switch the person turned on is the one they find, and
 *  turning it off takes back no more than they gave: "Tuning the radar" off
 *  never disconnects every assistant app. Shown nowhere before, it is
 *  Settings › AI's switch. */
function accessKind(access: AgentAccessState, before: AccessKind | null): AccessKind {
  if (!access.enabled) return "connect";
  if (setupRefused(access)) return "tuning";
  return before ?? "connect";
}

/** The setup's access switch for a screen, or null until access is read. It
 *  shows on every visit, on or off, so a person who turned it on still finds
 *  it after a reload and can turn it off where they turned it on. A screen
 *  keeps one for both of its steps, so the switch outlives the step it
 *  appeared on. */
export function useAccessSwitch(access: AgentAccessState | null): AccessKind | null {
  const [shown, setShown] = useState<AccessKind | null>(shownBefore);
  const kind = access ? accessKind(access, shown) : null;
  if (kind !== null && kind !== shown) setShown(kind);
  useEffect(() => {
    if (shown === null) return;
    try {
      tabStorage()?.setItem(SHOWN_KEY, shown);
    } catch {
      // A tab that cannot store it shows Settings › AI's switch after a reload.
    }
  }, [shown]);
  return kind;
}

/** The label over the sentence. */
export function SayLabel({ children = picksOnboardSay() }: { children?: ReactNode }) {
  return (
    <div className="invite-say">
      <span className="eyebrow">{children}</span>
    </div>
  );
}

/** The sentence to say, with the marks of the assistants it is said in at the
 *  field's start: the ones named, or none when the assistant is not known. */
export function SayField({ text, hosts }: { text: string; hosts: readonly Host[] }) {
  const [first, second] = hosts;
  if (!first) return <CopyField text={text} />;
  return (
    <CopyField
      text={text}
      lead={{
        mark: hosts.map((host) => <AssistantMark key={host} app={host} display={picksHost({ host })} size={16} />),
        label: second ? picksOnboardWorksWith() : picksOnboardInHost({ host: picksHost({ host: first }) }),
      }}
    />
  );
}

/** Step 1's action: the sentence to say, or the command for Terminal, and
 *  under it that setup waits in the assistant. `sentence` is the whole
 *  sentence for an assistant not yet connected; `connected` its second half. */
export function Invitation({ access, kind, onAccess, sentence, connected: short, accessLine }: {
  access: AgentAccessState | null;
  /** The screen's access switch, from `useAccessSwitch`. */
  kind: AccessKind | null;
  onAccess: (next: AgentAccessState) => void;
  sentence: string;
  connected: string;
  accessLine: string;
}) {
  const connected = connectedHosts(access);
  const [terminal, setTerminal] = useState(false);
  // An assistant that is connected needs only the sentence's second half,
  // said in one of the assistants that are.
  const said = connected.length > 0 ? short : sentence;
  return (
    <>
      <AccessLine access={access} kind={kind} onAccess={onAccess} line={accessLine} />
      {terminal && connected.length === 0 ? (
        <TerminalLines access={access} sentence={short} onBack={() => setTerminal(false)} />
      ) : (
        <>
          <SayLabel />
          <SayField key={said} text={said} hosts={connected.length > 0 ? connected : HOSTS} />
        </>
      )}
      <div className="invite-foot">
        <p className="invite-live" role="status">
          <i aria-hidden="true" />
          {picksOnboardWaiting()}
        </p>
        {connected.length === 0 && !terminal && (
          <Button variant="link" onClick={() => setTerminal(true)}>{picksOnboardTerminal()}</Button>
        )}
      </div>
    </>
  );
}

/** What refuses the setup's saves comes first, as a switch (`kind`, from
 *  `useAccessSwitch`; nothing while it is null). It reads on once the setup
 *  can save, and turning it off takes back what turning it on gave. `line`
 *  says what turning it on lets the assistant do, shown while it is off, as
 *  Settings › AI drops its own once on. */
export function AccessLine({ access, kind, onAccess, line }: {
  access: AgentAccessState | null;
  kind: AccessKind | null;
  onAccess: (next: AgentAccessState) => void;
  line: string;
}) {
  const { toast } = useToast();
  const [saving, setSaving] = useState(false);
  if (!access || !kind) return null;
  const label = kind === "tuning" ? aiAccessDialogTuningTheRadar() : aiAssistantsCardAllowAssistantAppsToConnect();
  const on = !setupRefused(access);
  const change = (next: boolean) => {
    setSaving(true);
    (next ? allowSetup(access) : refuseSetup(kind))
      .then(onAccess)
      .catch((e: unknown) => toast({ key: "assistant-setup-access", text: errorText(e), tone: "error" }))
      .finally(() => setSaving(false));
  };
  return (
    <div className="invite-access">
      <div>
        <b>{label}</b>
        {!on && <p>{line}</p>}
      </div>
      <Switch checked={on} disabled={saving} onChange={change} label={label} />
    </div>
  );
}

/** The fallback: the command in Terminal for the chosen assistant, then the
 *  sentence's second half in it. */
function TerminalLines({ access, sentence, onBack }: {
  access: AgentAccessState | null;
  sentence: string;
  onBack: () => void;
}) {
  const [host, setHost] = useState<Host>("claude-code");
  // The engine serves the command for each assistant it sets up.
  const command = access?.connect.find((item) => item.host === host)?.command
    ?? /* not copy */ `roleband connect ${host} --apply`;
  const name = picksHost({ host });
  return (
    <>
      <ol className="invite-terminal">
        <li>
          <span className="invite-terminal-label">{picksOnboardInTerminal()}</span>
          <Select
            label={picksOnboardTerminalHost()}
            value={host}
            onChange={setHost}
            options={HOSTS.map((value) => ({ value, label: picksHost({ host: value }) }))}
          />
          <CopyField
            key={command}
            text={command}
            className="invite-command"
            lead={{
              mark: <SquareTerminal width={16} height={16} strokeWidth={2} aria-hidden="true" focusable="false" />,
              label: picksOnboardInTerminalHost({ host: name }),
            }}
          />
        </li>
        <li>
          <span className="invite-terminal-label">{picksOnboardInHost({ host: name })}</span>
          <CopyField
            text={sentence}
            className="invite-command"
            lead={{ mark: <AssistantMark app={host} display={name} size={16} />, label: picksOnboardInHost({ host: name }) }}
          />
        </li>
      </ol>
      <p className="invite-back">
        <Button variant="link" onClick={onBack}>{picksOnboardBack()}</Button>
      </p>
    </>
  );
}

/** The number of dots in the picture's field, unless a screen asks for more. */
export const DOTS = 180;

/** The picture's left side: a figure and its caption over a field of dots.
 *  `dot` gives each dot's look (`is-lit`, `is-read`, `is-now`, `is-out`,
 *  `is-gold`), or none for the field's grey. */
export function DotField({ figure, caption, dot, count = DOTS, children }: {
  figure?: ReactNode;
  caption?: ReactNode;
  dot: (index: number) => string | undefined;
  /** Twenty to a row. */
  count?: number;
  /** Laid over the dots, in their box: the light (FieldLight). */
  children?: ReactNode;
}) {
  return (
    <div className="invite-field">
      {figure !== undefined && (
        <p className="invite-count">
          <span className="invite-figure">{figure}</span>
          <span>{caption}</span>
        </p>
      )}
      <div className="invite-dots-box">
        <div className="invite-dots" aria-hidden="true">
          {Array.from({ length: count }, (_, i) => <i key={i} className={dot(i)} />)}
        </div>
        {children}
      </div>
    </div>
  );
}

/** The arrow from the field to the result. While an assistant is at setup its
 *  shaft marches toward the result. */
export function PictureArrow({ moving }: { moving: boolean }) {
  return (
    <svg className={`invite-arrow${moving ? " is-moving" : ""}`} viewBox="0 0 72 24" aria-hidden="true">
      {/* Marching, the shaft stops short of the head so no dash runs into it. */}
      <path className="invite-shaft" d={moving ? "M2 12h60" : "M2 12h64"} />
      <path d="m60 6 6 6-6 6" />
    </svg>
  );
}

/** A small round light: the picture's lit dot, a card's head, the mark of an
 *  assistant not named. */
export function Glow({ off = false }: { off?: boolean }) {
  return <i className={`invite-glow${off ? " is-off" : ""}`} />;
}
