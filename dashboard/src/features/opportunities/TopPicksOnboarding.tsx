import { useCallback, useEffect, useRef, useState } from "react";
import { aiAccessDialogTuningTheRadar, aiAssistantsCardAllowAssistantAppsToConnect } from "../../copy/gen/ai";
import {
  picksHost,
  picksOnboardAccess,
  picksOnboardBack,
  picksOnboardCarryOn,
  picksOnboardCount,
  picksOnboardFootnote,
  picksOnboardHeadline,
  picksOnboardInHost,
  picksOnboardInTerminal,
  picksOnboardKnowing,
  picksOnboardKnowingLead,
  picksOnboardLine,
  picksOnboardProgress,
  picksOnboardQuiet,
  picksOnboardReading,
  picksOnboardReadingCount,
  picksOnboardReadingLead,
  picksOnboardReasonMore,
  picksOnboardReasonMoreLead,
  picksOnboardReasonWork,
  picksOnboardReasonWorkLead,
  picksOnboardSay,
  picksOnboardSentence,
  picksOnboardSentenceConnected,
  picksOnboardStarting,
  picksOnboardStartingLead,
  picksOnboardStepArrive,
  picksOnboardStepSay,
  picksOnboardTerminal,
  picksOnboardTerminalHost,
  picksOnboardWaiting,
  picksOnboardWorksWith,
} from "../../copy/gen/picks";
import { shellNavTopPicks } from "../../copy/gen/shell";
import { F } from "../../copy/runtime";
import { api, type AgentAccessState, type PicksState } from "../../api";
import { errorText } from "../../api/errorText";
import { useMissionStats } from "../../context/MissionState";
import { useVisibleInterval } from "../../hooks/useVisibleInterval";
import { Onboarding } from "../../patterns/onboarding/Onboarding";
import { AssistantMark, Button, CopyField, Msg, Select, Switch, useToast } from "../../ui";
import { latestCaller, setupView, type SetupView } from "./setupProgress";
import "./top-picks-onboarding.css";

/** How often onboarding reads what the conversation has saved, and whether
 *  an assistant has connected, while it is on screen. */
export const ONBOARD_POLL_MS = 3_000;

type App = AgentAccessState["apps"][number];
/** The assistants `roleband connect` sets up. */
type Host = AgentAccessState["connect"][number]["host"];

const HOSTS: readonly Host[] = ["claude-code", "codex"];

/** The assistant whose own files say it is connected, in the order Settings
 *  lists them. The files are all it reads: a host stays installed while
 *  assistant apps may not connect, so this is no answer to whether one can. */
function connectedHost(access: AgentAccessState | null): Host | null {
  return HOSTS.find((host) => access?.apps.some((app) => app.app === host && app.connection === "connected")) ?? null;
}

/* Top picks before it is set up: the Onboarding pattern in two steps. Step 1
   is one sentence the person says in their assistant, which connects it and
   starts the setup conversation there; Terminal is the quiet fallback. While
   setup goes on in the assistant, read from `GET /api/picks/state` and the
   assistants' last calls while it is on screen, the steps become a line of
   progress (setupProgress.ts decides where it stands); every detail stays in
   the chat. It gives way to the list (step 2) once the checks are set up.
   Nothing here asks the person a question of its own. */
export function TopPicksOnboarding({ picks, onPicksChange }: {
  picks: PicksState;
  onPicksChange: (next: PicksState) => void;
}) {
  const [access, setAccess] = useState<AgentAccessState | null>(null);
  // A read answers unless a read of the same kind that started after it has
  // answered already: an older answer never overwrites a newer one, and reads
  // slower than the interval still answer.
  const started = useRef({ picks: 0, access: 0 });
  const answered = useRef({ picks: 0, access: 0 });
  // The clock the live checks read, moved on with each read.
  const [now, setNow] = useState(() => Date.now());
  const poll = useCallback(() => {
    setNow(Date.now());
    const picksRead = ++started.current.picks;
    api.picksState()
      .then((next) => {
        if (picksRead <= answered.current.picks) return;
        answered.current.picks = picksRead;
        onPicksChange(next);
      })
      .catch(() => {});
    const accessRead = ++started.current.access;
    api.agentAccess()
      .then((next) => {
        if (accessRead <= answered.current.access) return;
        answered.current.access = accessRead;
        setAccess(next);
      })
      .catch(() => {});
  }, [onPicksChange]);
  useVisibleInterval(poll, ONBOARD_POLL_MS);
  // A save answers for every read started before it: a read that left before
  // the save cannot put the old access back.
  const saved = useCallback((next: AgentAccessState) => {
    answered.current.access = started.current.access;
    setAccess(next);
  }, []);

  // Where the mark was last drawn: it never moves back.
  const shown = useRef(0);
  const view = setupView({
    setup: picks.setup, apps: access?.apps ?? null, reading: picks.reading, now, previous: shown.current,
  });
  useEffect(() => {
    shown.current = view.state === "first" ? 0 : view.at;
  });

  const steps = [picksOnboardStepSay(), picksOnboardStepArrive()];
  if (view.state !== "first") {
    const caller = latestCaller(access?.apps ?? []);
    const host = picksHost({ host: caller ?? "" });
    const own = isHost(caller) ? caller : null;
    const quiet = view.state === "quiet";
    return (
      <Onboarding
        className="picks-onboard"
        headline={picksOnboardHeadline()}
        line={picksOnboardLine()}
        picture={<PickPicture view={view} />}
        steps={steps}
        current={1}
        progress={{
          at: view.at,
          label: picksOnboardProgress(),
          quiet,
          mark: own
            ? <AssistantMark app={own} display={picksHost({ host: own })} size={14} lit={!quiet} />
            : <i className="picks-picture-glow" />,
          status: <SetupStatus view={view} host={host} />,
        }}
        footnote={view.state === "reading" ? undefined : picksOnboardFootnote()}
      >
        {access && setupRefused(access) && <AccessLine access={access} onAccess={saved} />}
        {quiet && (
          <>
            <div className="picks-onboard-say">
              <span className="picks-onboard-label">{picksOnboardCarryOn({ host: caller ?? "other" })}</span>
              {own && (
                <span className="picks-onboard-marks" aria-hidden="true">
                  <AssistantMark app={own} display={picksHost({ host: own })} size={16} />
                </span>
              )}
            </div>
            <CopyField text={picksOnboardSentenceConnected()} />
          </>
        )}
      </Onboarding>
    );
  }
  return (
    <Onboarding
      className="picks-onboard"
      headline={picksOnboardHeadline()}
      line={picksOnboardLine()}
      picture={<PickPicture />}
      steps={steps}
      current={0}
      footnote={picksOnboardFootnote()}
    >
      <Invitation access={access} onAccess={saved} />
    </Onboarding>
  );
}

function isHost(app: App["app"] | null): app is Host {
  return HOSTS.some((host) => host === app);
}

/** The line under the progress: who is at work and where to answer, or that
 *  setup waits in the chat. */
function SetupStatus({ view, host }: { view: Exclude<SetupView, { state: "first" }>; host: string }) {
  switch (view.state) {
    case "starting":
      return <Msg of={picksOnboardStarting} elems={{ lead: <b>{picksOnboardStartingLead({ host })}</b> }} />;
    case "knowing":
      return <Msg of={picksOnboardKnowing} elems={{ lead: <b>{picksOnboardKnowingLead({ host })}</b> }} />;
    case "reading":
      return <Msg of={picksOnboardReading} elems={{ lead: <b>{picksOnboardReadingLead({ host })}</b> }} />;
    case "quiet":
      return picksOnboardQuiet();
  }
}

/** Step 1's action: the sentence to say, or the command for Terminal, and
 *  under it that setup waits in the assistant. */
function Invitation({ access, onAccess }: {
  access: AgentAccessState | null;
  onAccess: (next: AgentAccessState) => void;
}) {
  const connected = connectedHost(access);
  const [terminal, setTerminal] = useState(false);
  // An assistant that is connected needs only the sentence's second half.
  const sentence = connected ? picksOnboardSentenceConnected() : picksOnboardSentence();
  return (
    <>
      {access && setupRefused(access) && <AccessLine access={access} onAccess={onAccess} />}
      {terminal && !connected ? (
        <TerminalLines access={access} onBack={() => setTerminal(false)} />
      ) : (
        <>
          <div className="picks-onboard-say">
            <span className="picks-onboard-label">{picksOnboardSay()}</span>
            <span className="picks-onboard-marks" role="img" aria-label={picksOnboardWorksWith()}>
              <span aria-hidden="true"><AssistantMark app="claude-code" display={picksHost({ host: "claude-code" })} size={16} /></span>
              <span aria-hidden="true"><AssistantMark app="codex" display={picksHost({ host: "codex" })} size={16} /></span>
            </span>
          </div>
          <CopyField key={sentence} text={sentence} />
        </>
      )}
      <div className="picks-onboard-foot">
        <p className="picks-onboard-live" role="status">
          <i aria-hidden="true" />
          {picksOnboardWaiting()}
        </p>
        {!connected && !terminal && (
          <Button variant="link" onClick={() => setTerminal(true)}>{picksOnboardTerminal()}</Button>
        )}
      </div>
    </>
  );
}

/** The setup conversation saves through changes in the "Tuning the radar"
 *  group: the engine refuses them unless assistant apps may connect, may make
 *  changes, and that group is on (a group left out is on). */
function setupRefused(access: AgentAccessState): boolean {
  return !access.enabled || !access.allow_writes || access.groups.tuning_radar === "off";
}

/** What refuses the setup's saves comes first, as a switch: Settings › AI's
 *  own switch while assistant apps may not connect, else its "Tuning the
 *  radar" change, each saved the way Settings › AI saves it. */
function AccessLine({ access, onAccess }: {
  access: AgentAccessState;
  onAccess: (next: AgentAccessState) => void;
}) {
  const { toast } = useToast();
  const [saving, setSaving] = useState(false);
  const label = access.enabled ? aiAccessDialogTuningTheRadar() : aiAssistantsCardAllowAssistantAppsToConnect();
  const allow = (next: boolean) => {
    if (!next) return;
    setSaving(true);
    // On a connection that makes no changes, the engine turns on only the
    // group named; every other kind of change stays off.
    const tuning = () => api.patchAgentAccess({ groups: { tuning_radar: "on" } });
    const open = access.enabled
      ? tuning()
      : api.setAgentAccess({ enabled: true, allow_writes: true })
        .then((opened) => (opened.groups.tuning_radar === "off" ? tuning() : opened));
    open
      .then(onAccess)
      .catch((e: unknown) => toast({ key: "top-picks-access", text: errorText(e), tone: "error" }))
      .finally(() => setSaving(false));
  };
  return (
    <div className="picks-onboard-access">
      <div>
        <b>{label}</b>
        <p>{picksOnboardAccess()}</p>
      </div>
      <Switch checked={false} disabled={saving} onChange={allow} label={label} />
    </div>
  );
}

/** The fallback: the command in Terminal for the chosen assistant, then the
 *  sentence's second half in it. */
function TerminalLines({ access, onBack }: { access: AgentAccessState | null; onBack: () => void }) {
  const [host, setHost] = useState<Host>("claude-code");
  // The engine serves the command for each assistant it sets up.
  const command = access?.connect.find((item) => item.host === host)?.command
    ?? /* not copy */ `roleband connect ${host} --apply`;
  const name = picksHost({ host });
  return (
    <>
      <ol className="picks-onboard-terminal">
        <li>
          <span className="picks-onboard-terminal-label">{picksOnboardInTerminal()}</span>
          <Select
            label={picksOnboardTerminalHost()}
            value={host}
            onChange={setHost}
            options={HOSTS.map((value) => ({ value, label: picksHost({ host: value }) }))}
          />
          <CopyField key={command} text={command} className="picks-onboard-command" />
        </li>
        <li>
          <span className="picks-onboard-terminal-label">{picksOnboardInHost({ host: name })}</span>
          <CopyField text={picksOnboardSentenceConnected()} className="picks-onboard-command" />
        </li>
      </ol>
      <p className="picks-onboard-back">
        <Button variant="link" onClick={onBack}>{picksOnboardBack()}</Button>
      </p>
    </>
  );
}

/** The number of dots in the picture's field, and the few of them lit. */
const DOTS = 180;
const LIT = new Set([27, 76, 113]);

/** Each dot's look while a run is read: those before the one being read are
 *  read and dim but the picks stay lit, the one being read is bright, the rest
 *  wait. A run's roles are spread over the whole field. */
function readDot(i: number, read: number, total: number): string | undefined {
  const upTo = Math.round((read / total) * DOTS);
  if (i === upTo) return "is-now";
  if (i > upTo) return undefined;
  return LIT.has(i) ? "is-lit" : "is-read";
}

/* The picture: today's new roles as a field of dots with a few lit, an arrow,
   and a pick drawn as the row it will be, with blank bars for its title and
   facts and two reasons anyone can read as their own. It shows the shape of
   the result, never a sample of a role. Before any new role is counted today
   the figure and its caption are left out, and the field stands alone. While
   an assistant is at setup the arrow marches; while it reads a run the field
   is read in order under the count of roles read, and the card is lit. */
function PickPicture({ view }: { view?: SetupView }) {
  const count = useMissionStats()?.new_today ?? 0;
  const reading = view?.state === "reading" ? view : null;
  const moving = view !== undefined && view.state !== "quiet" && view.state !== "first";
  return (
    <div className="picks-picture">
      <div className="picks-picture-field">
        {reading ? (
          <p className="picks-picture-count">
            <span className="picks-picture-figure">{F(reading.read)}</span>
            <span>{picksOnboardReadingCount({ total: reading.total })}</span>
          </p>
        ) : count > 0 && (
          <p className="picks-picture-count">
            <span className="picks-picture-figure">{F(count)}</span>
            <span>{picksOnboardCount({ count })}</span>
          </p>
        )}
        <div className="picks-picture-dots" aria-hidden="true">
          {Array.from({ length: DOTS }, (_, i) => (
            <i key={i} className={reading ? readDot(i, reading.read, reading.total) : LIT.has(i) ? "is-lit" : undefined} />
          ))}
        </div>
      </div>
      <svg className={`picks-picture-arrow${moving ? " is-moving" : ""}`} viewBox="0 0 72 24" aria-hidden="true">
        {/* Marching, the shaft stops short of the head so no dash runs into it. */}
        <path className="picks-picture-shaft" d={moving ? "M2 12h60" : "M2 12h64"} />
        <path d="m60 6 6 6-6 6" />
      </svg>
      <div className={`picks-picture-card${reading ? " is-reading" : ""}`}>
        <div className="picks-picture-card-head" aria-hidden="true">
          <i className="picks-picture-glow" />
          <span className="picks-picture-label">{shellNavTopPicks()}</span>
          <i className="picks-picture-bar is-tag" />
        </div>
        <div className="picks-picture-row" aria-hidden="true">
          <i className="picks-picture-bar is-title" />
          <span>
            <i className="picks-picture-bar is-fact" />
            <i className="picks-picture-bar is-fact-short" />
            <i className="picks-picture-bar is-fact-long" />
          </span>
        </div>
        <ul className="picks-picture-reasons">
          <li><Msg of={picksOnboardReasonWork} elems={{ lead: <b>{picksOnboardReasonWorkLead()}</b> }} /></li>
          <li><Msg of={picksOnboardReasonMore} elems={{ lead: <b>{picksOnboardReasonMoreLead()}</b> }} /></li>
        </ul>
        <div className="picks-picture-more" aria-hidden="true">
          <span><i className="picks-picture-glow" /><i className="picks-picture-bar is-more" /></span>
          <span><i className="picks-picture-glow" /><i className="picks-picture-bar is-more-long" /></span>
        </div>
      </div>
    </div>
  );
}
