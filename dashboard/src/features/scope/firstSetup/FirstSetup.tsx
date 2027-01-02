import { useCallback, useEffect, useId, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { number as copyNumber } from "../../../copy/format";
import {
  picksHost,
  picksOnboardCarryOn,
  picksOnboardKnowing,
  picksOnboardKnowingLead,
  picksOnboardProgress,
  picksOnboardQuiet,
  picksOnboardStarting,
  picksOnboardStartingLead,
  picksOnboardStepSay,
} from "../../../copy/gen/picks";
import {
  profileSetupAssistantAccess,
  profileSetupAssistantFootnote,
  profileSetupAssistantHeadline,
  profileSetupAssistantLine,
  profileSetupAssistantReady,
  profileSetupAssistantReadyLead,
  profileSetupAssistantSentence,
  profileSetupAssistantSentenceConnected,
  profileSetupAssistantStepScan,
  profileSetupDoorAssistant,
  profileSetupDoorAssistantLine,
  profileSetupDoorAssistantNeeds,
  profileSetupDoorAssistantProgress,
  profileSetupDoorAssistantSaved,
  profileSetupDoorAssistantTime,
  profileSetupDoorHand,
  profileSetupDoorHandLeft,
  profileSetupDoorHandLine,
  profileSetupDoorHandSaved,
  profileSetupDoorHandTime,
  profileSetupDoorsLine,
  profileSetupDoorsQuestion,
  profileSetupDoorsReadFailed,
  profileSetupLater,
  profileSetupRadarCard,
  profileSetupReachCaption,
  profileSetupReachFigure,
  profileSetupTitle,
  profileWelcomeWizardBack,
} from "../../../copy/gen/profile";
import { roundCount } from "../../../counts";
import { api, type AgentAccessState, type FirstSetupState } from "../../../api";
import { useAsyncResource } from "../../../hooks/useAsyncResource";
import { useVisibleInterval } from "../../../hooks/useVisibleInterval";
import {
  AccessLine,
  DotField,
  Glow,
  connectSelf,
  Invitation,
  PictureArrow,
  SayField,
  SayLabel,
  allowSetup,
  isHost,
  setupRefused,
  useAccessSwitch,
} from "../../../patterns/assistantInvite/AssistantInvite";
import { FieldLight } from "../../../patterns/assistantInvite/FieldLight";
import type { FieldMood } from "../../../patterns/assistantInvite/fieldWalk";
import { Onboarding } from "../../../patterns/onboarding/Onboarding";
import {
  ASSISTANT_SETUP_PATH,
  DOORS_PATH,
  SETUP_PATH,
  forgetSetupProbe,
} from "../../../routing/setupMode";
import { AssistantMark, Button, Icon, Msg } from "../../../ui";
import { commonTryAgain } from "../../../copy/gen/common";
import { keepSetupStash, readSetupStash } from "../setupStash";
import { useSetupZoom } from "../setupZoom";
import { SHARING_REVIEW } from "../sharingReview";
import { RadarPyramid } from "../walk/RadarPyramid";
import { STEPS } from "../walk/walkSteps";
import { carryOn, draftCities, handOff, radarValues } from "./handOff";
import {
  ANSWERS,
  FIELD_DOTS,
  FUNNEL,
  assistantView,
  doorsView,
  firstOpenStep,
  lightDot,
  savedAnswers,
  showsFootnote,
  thinnedDots,
  thinningOrder,
  type Answer,
  type AssistantView,
  type DoorsView,
} from "./setupView";
import "../welcome/welcome.css";
import "./firstSetup.css";

/* First setup after the welcome: two doors, then setup in the person's
   assistant followed on screen, or Profile's walk by hand. Both ways reach the
   same radar; the walk carries on from what an assistant saved. The doors
   and the assistant screen decide what they show in setupView.ts; this file
   only draws it. */

/** How often the assistant screen reads where setup stands while it is on
 *  screen, as Top picks' onboarding does. */
export const SETUP_POLL_MS = 3_000;

/** The two quiet ways out at the top of the page: Back, and Set up later,
 *  where the walk by hand keeps it. */
function WaysOut({ onBack }: { onBack: () => void }) {
  const navigate = useNavigate();
  return (
    <div className="setup-ways">
      <Button variant="link" className="ui-btn-quiet" onClick={onBack}>{profileWelcomeWizardBack()}</Button>
      <Button variant="link" className="ui-btn-quiet" onClick={() => navigate("/", { replace: true })}>
        {profileSetupLater()}
      </Button>
    </div>
  );
}

/* ---------------------------------------------------------------- doors -- */

export function SetupDoors() {
  useSetupZoom(true);
  const navigate = useNavigate();
  const setup = useAsyncResource((signal) => api.firstSetupState(signal), []);
  const view = doorsView(setup.data ?? null);
  const [leaving, setLeaving] = useState(false);
  // By hand was chosen before the read of what an assistant saved answered.
  const [handWaits, setHandWaits] = useState(false);
  const [handFailed, setHandFailed] = useState(false);
  // A choice still on its way when the person leaves the doors goes nowhere.
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => { here.current = false; };
  }, []);
  const go = useCallback((path: string, options?: { state: unknown }) => {
    if (here.current) navigate(path, options);
  }, [navigate]);

  // Choosing the assistant lets assistant apps connect and make the setup's
  // changes; a refusal leaves its switch on the next screen.
  const withAssistant = () => {
    if (leaving) return;
    setLeaving(true);
    api.agentAccess()
      .then((access) => (setupRefused(access) ? allowSetup(access) : access))
      .catch(() => null)
      .finally(() => go(ASSISTANT_SETUP_PATH));
  };
  // By hand carries on from what an assistant saved: the walk keeps its
  // answers in the setup stash, so they are written there, beside the ones
  // the walk holds already, and the walk opens on the first step they leave
  // open. It goes only once they are written: a failed read stays here with
  // Try again, so no saved answer is dropped on the way.
  const handOver = useCallback((state: FirstSetupState) => {
    const saved = savedAnswers(state);
    if (saved.length === 0) {
      go(SETUP_PATH);
      return;
    }
    setLeaving(true);
    api.scopeCatalog(draftCities(state))
      .then((catalog) => {
        keepSetupStash(carryOn(readSetupStash(), handOff(state, catalog), catalog));
        go(SETUP_PATH, { state: { setupStep: firstOpenStep(saved) } });
      })
      .catch(() => {
        if (!here.current) return;
        setLeaving(false);
        setHandFailed(true);
      });
  }, [go]);
  const byHand = () => {
    if (leaving) return;
    setHandFailed(false);
    if (setup.data) {
      handOver(setup.data);
      return;
    }
    if (setup.error) setup.retry();
    setHandWaits(true);
  };
  useEffect(() => {
    if (!handWaits) return;
    if (setup.data) {
      setHandWaits(false);
      handOver(setup.data);
    } else if (setup.error) {
      setHandWaits(false);
      setHandFailed(true);
    }
  }, [handWaits, setup.data, setup.error, handOver]);

  return (
    <main className="main settings-view welcome-main setup-first">
      <WaysOut onBack={() => navigate("/welcome", { state: SHARING_REVIEW })} />
      <section className="onboard setup-doors-page" aria-labelledby="setup-doors-title">
        <header className="onboard-head">
          <h2 id="setup-doors-title" className="onboard-headline">{profileSetupTitle()}</h2>
          <p className="onboard-line">{profileSetupDoorsLine()}</p>
        </header>
        <div className="setup-doors">
          <AssistantDoor view={view.assistant} onChoose={withAssistant} />
          <HandDoor view={view.hand} onChoose={byHand} />
        </div>
        {handFailed && (
          <p className="setup-doors-failed" role="alert">
            {profileSetupDoorsReadFailed()}
            <Button variant="link" onClick={byHand}>{commonTryAgain()}</Button>
          </p>
        )}
      </section>
    </main>
  );
}

function Door({ title, line, fact, marks, picture, off = false, onChoose }: {
  title: string;
  line: string;
  fact: string;
  marks?: ReactNode;
  picture: ReactNode;
  off?: boolean;
  onChoose: () => void;
}) {
  const id = useId();
  // The whole door is the target: one control, named by the title and
  // stretched over the door unseen, so the door itself shows the press and
  // wears the ring.
  return (
    <div className={`setup-door${off ? " is-off" : ""}`}>
      <Button
        variant="link"
        className="setup-door-go"
        aria-labelledby={`${id}-title`}
        aria-describedby={`${id}-line ${id}-fact`}
        onClick={onChoose}
      />
      <span className="setup-door-picture" aria-hidden="true">{picture}</span>
      <span className="setup-door-body">
        <span className="setup-door-title">
          <span id={`${id}-title`}>{title}</span>
          <Icon name="arrowRight" size={18} />
        </span>
        <span className="setup-door-line" id={`${id}-line`}>{line}</span>
        <span className="setup-door-fact">
          <span className="eyebrow" id={`${id}-fact`}>{fact}</span>
          {marks}
        </span>
      </span>
    </div>
  );
}

function AssistantDoor({ view, onChoose }: { view: DoorsView["assistant"]; onChoose: () => void }) {
  const line = view.fact === "saved"
    ? profileSetupDoorAssistantSaved({ host: isHost(view.host) ? view.host : "other", count: view.saved, n: copyNumber(view.saved) })
    : profileSetupDoorAssistantLine();
  const fact = view.fact === "saved"
    ? profileSetupDoorAssistantProgress({ saved: copyNumber(view.saved), total: copyNumber(ANSWERS.length) })
    : view.fact === "needs" ? profileSetupDoorAssistantNeeds() : profileSetupDoorAssistantTime();
  return (
    <Door
      title={profileSetupDoorAssistant()}
      line={line}
      fact={fact}
      off={view.fact === "needs"}
      onChoose={onChoose}
      marks={(
        <span className="setup-door-marks" aria-hidden="true">
          <AssistantMark app="claude-code" display={picksHost({ host: "claude-code" })} size={14} />
          <AssistantMark app="codex" display={picksHost({ host: "codex" })} size={14} />
        </span>
      )}
      picture={<ChatDrawing />}
    />
  );
}

function HandDoor({ view, onChoose }: { view: DoorsView["hand"]; onChoose: () => void }) {
  const left = view.fact === "left";
  return (
    <Door
      title={profileSetupDoorHand()}
      line={left ? profileSetupDoorHandSaved({ count: view.saved, n: copyNumber(view.saved) }) : profileSetupDoorHandLine()}
      fact={left ? profileSetupDoorHandLeft({ count: view.left, n: copyNumber(view.left) }) : profileSetupDoorHandTime()}
      onChoose={onChoose}
      picture={<WalkDrawing done={left ? view.saved : 0} />}
    />
  );
}

/** The first door's drawing: a chat that opens with the conversation's own
 *  first question, an answer, and the radar it becomes. */
function ChatDrawing() {
  return (
    <span className="setup-chat">
      <span className="setup-bubble">
        <AssistantMark app="claude-code" display={picksHost({ host: "claude-code" })} size={14} />
        <span className="setup-bubble-text">{profileSetupDoorsQuestion()}</span>
      </span>
      <span className="setup-bubble is-mine">
        <span className="setup-bubble-words"><i className="setup-bar" /><i className="setup-bar" /></span>
      </span>
      <span className="setup-bubble">
        <AssistantMark app="claude-code" display={picksHost({ host: "claude-code" })} size={14} />
        <span className="setup-bubble-table">
          {Array.from({ length: 6 }, (_, i) => <i key={i} className="setup-bar" />)}
        </span>
      </span>
    </span>
  );
}

/** The second door's drawing: the walk in small, its seven tabs, one question
 *  and its funnel. `done` steps are answered. */
function WalkDrawing({ done }: { done: number }) {
  const on = Math.min(done, ANSWERS.length - 1);
  return (
    <span className="setup-walk" style={{ "--setup-walk-share": `${((on + 1) / ANSWERS.length) * 100}%` } as CSSProperties}>
      <span className="setup-walk-tabs">
        {ANSWERS.map((answer, i) => <i key={answer} className={i === on ? "is-lit" : undefined} />)}
      </span>
      <span className="setup-walk-body">
        <span className="setup-walk-card">
          <i className="setup-bar is-question" />
          <span className="setup-walk-cells"><i className="is-lit" /><i /><i /><i /></span>
          <span className="setup-walk-foot"><i /><i className="is-go" /></span>
        </span>
        <RadarPyramid funnel={FUNNEL.map((_, i) => i < Math.max(done, 1))} small />
      </span>
    </span>
  );
}

/* ------------------------------------------------------ assistant screen -- */

export function AssistantSetup() {
  useSetupZoom(true);
  const navigate = useNavigate();
  const [state, setState] = useState<FirstSetupState | null>(null);
  const [access, setAccess] = useState<AgentAccessState | null>(null);
  // A read answers unless a newer read of the same kind has answered already.
  const started = useRef({ state: 0, access: 0 });
  const answered = useRef({ state: 0, access: 0 });
  const [now, setNow] = useState(() => Date.now());
  const poll = useCallback(() => {
    setNow(Date.now());
    const stateRead = ++started.current.state;
    api.firstSetupState()
      .then((next) => {
        if (stateRead <= answered.current.state) return;
        answered.current.state = stateRead;
        setState(next);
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
  }, []);
  useVisibleInterval(poll, SETUP_POLL_MS);
  // A save answers for every read started before it.
  const saved = useCallback((next: AgentAccessState) => {
    answered.current.access = started.current.access;
    setAccess(next);
  }, []);
  const kind = useAccessSwitch(access);

  // Where the mark was last drawn: it never moves back.
  const shown = useRef(0);
  const view: AssistantView = state ? assistantView({ state, now, previous: shown.current }) : { state: "first" };
  useEffect(() => {
    shown.current = "at" in view ? view.at : 0;
  });
  // The person said yes in the chat: the Board takes over, its first scan running.
  const finished = view.state === "finished";
  useEffect(() => {
    if (!finished) return;
    forgetSetupProbe();
    navigate("/", { replace: true });
  }, [finished, navigate]);

  const answers = state ? savedAnswers(state) : [];
  const steps = [picksOnboardStepSay(), profileSetupAssistantStepScan()];
  const back = () => navigate(DOORS_PATH);
  const picture = (
    <SetupPicture
      state={state}
      saved={answers}
      mood={MOOD[view.state]}
      moving={view.state === "starting" || view.state === "knowing" || view.state === "ready"}
    />
  );

  if (view.state === "first" || view.state === "finished") {
    return (
      <main className="main settings-view welcome-main setup-first">
        <WaysOut onBack={back} />
        <Onboarding
          className="setup-onboard"
          headline={profileSetupAssistantHeadline()}
          line={profileSetupAssistantLine()}
          picture={picture}
          steps={steps}
          current={0}
          footnote={profileSetupAssistantFootnote()}
        >
          <Invitation
            access={access}
            kind={kind}
            onAccess={saved}
            sentence={profileSetupAssistantSentence({ command: connectSelf(access) })}
            connected={profileSetupAssistantSentenceConnected()}
            accessLine={profileSetupAssistantAccess()}
          />
        </Onboarding>
      </main>
    );
  }

  const caller = state?.last_call?.host ?? null;
  const own = isHost(caller) ? caller : null;
  const host = picksHost({ host: caller ?? "" });
  const quiet = view.state === "quiet";
  return (
    <main className="main settings-view welcome-main setup-first">
      <WaysOut onBack={back} />
      <Onboarding
        className="setup-onboard"
        headline={profileSetupAssistantHeadline()}
        line={profileSetupAssistantLine()}
        picture={picture}
        steps={steps}
        current={1}
        progress={{
          at: view.at,
          label: picksOnboardProgress(),
          quiet,
          mark: own
            ? <AssistantMark app={own} display={picksHost({ host: own })} size={14} lit={!quiet} />
            : <Glow off={quiet} />,
          status: <SetupStatus view={view} host={host} />,
        }}
        footnote={showsFootnote(view) ? profileSetupAssistantFootnote() : undefined}
      >
        <AccessLine access={access} kind={kind} onAccess={saved} line={profileSetupAssistantAccess()} />
        {quiet && (
          <>
            <SayLabel>{picksOnboardCarryOn({ host: caller ?? "other" })}</SayLabel>
            <SayField text={profileSetupAssistantSentenceConnected()} hosts={own ? [own] : []} />
          </>
        )}
      </Onboarding>
    </main>
  );
}

/** The line under the progress: who is at work and where to answer, or that
 *  setup waits in the chat. */
function SetupStatus({ view, host }: { view: Exclude<AssistantView, { state: "first" | "finished" }>; host: string }) {
  switch (view.state) {
    case "starting":
      return <Msg of={picksOnboardStarting} elems={{ lead: <b>{picksOnboardStartingLead({ host })}</b> }} />;
    case "knowing":
      return <Msg of={picksOnboardKnowing} elems={{ lead: <b>{picksOnboardKnowingLead({ host })}</b> }} />;
    case "ready":
      return <Msg of={profileSetupAssistantReady} elems={{ lead: <b>{profileSetupAssistantReadyLead()}</b> }} />;
    case "quiet":
      return picksOnboardQuiet();
  }
}

const MOOD: Record<AssistantView["state"], FieldMood> = {
  first: "waits", starting: "asks", knowing: "asks", ready: "asks", quiet: "sleeps", finished: "waits",
};

/* The picture: every company within reach as a field of dots, an arrow, and
   the radar they will be narrowed to as an empty funnel with its five names.
   Each saved answer thins the field a little; the five the funnel draws fill
   their level and brighten its name, and its value is one hover away. The pay
   floor and the companies are not written: they thin the field and move the
   mark. With every answer saved the card is lit and what is left of the field
   turns gold. The light stands on the field once it is known how far setup is,
   so he greets nobody who is half way. */
function SetupPicture({ state, saved, mood, moving }: {
  state: FirstSetupState | null;
  saved: readonly Answer[];
  mood: FieldMood;
  moving: boolean;
}) {
  const directory = useAsyncResource(() => api.companyDirectoryStatus(), [], { keep: "companies/directory-status" });
  const reach = directory.data && !directory.data.following && directory.data.size > 0 ? roundCount(directory.data.size) : 0;
  const ready = saved.length === ANSWERS.length;
  const rank = useMemo(() => {
    const out = new Array<number>(FIELD_DOTS);
    thinningOrder(FIELD_DOTS).forEach((dot, at) => { out[dot] = at; });
    return out;
  }, []);
  const out = thinnedDots(saved.length, FIELD_DOTS);
  const cities = state ? draftCities(state).join(",") : "";
  // The catalog names the saved answers in the tips; nothing to name, nothing read.
  const named = saved.some((answer) => FUNNEL.some((level) => level.answer === answer));
  const catalog = useAsyncResource(
    () => (named ? api.scopeCatalog(cities ? cities.split(",") : []) : Promise.resolve(null)),
    [cities, named],
  );
  const values = state && catalog.data ? radarValues(state, catalog.data) : {};
  return (
    <div className="setup-picture">
      <DotField
        figure={reach > 0 ? profileSetupReachFigure({ atLeast: copyNumber(reach) }) : undefined}
        caption={profileSetupReachCaption()}
        dot={(i) => (rank[i] < out ? "is-out" : ready ? "is-gold" : undefined)}
        count={FIELD_DOTS}
      >
        {state && <FieldLight mood={mood} dot={lightDot(saved.length)} answered={saved.length} />}
      </DotField>
      <PictureArrow moving={moving} />
      <RadarCard saved={saved} values={values} lit={ready} />
    </div>
  );
}

function RadarCard({ saved, values, lit }: {
  saved: readonly Answer[];
  values: Partial<Record<string, string>>;
  lit: boolean;
}) {
  const id = useId();
  // A level pressed keeps its value shown until the focus leaves it.
  const [shown, setShown] = useState<string | null>(null);
  const filled = FUNNEL.map((level) => saved.includes(level.answer));
  return (
    <div className={`panel setup-radar${lit ? " is-lit" : ""}`}>
      <div className="setup-radar-head">
        <Glow off={saved.length === 0} />
        <span className="eyebrow setup-radar-label" id={`${id}-label`}>{profileSetupRadarCard()}</span>
      </div>
      <div className="setup-radar-body">
        <RadarPyramid funnel={filled} />
        <ul className="setup-radar-levels" aria-labelledby={`${id}-label`}>
          {FUNNEL.map((level, i) => {
            const name = STEPS.find((step) => step.id === level.step)?.label ?? level.step;
            const value = filled[i] ? values[level.step] : undefined;
            const tip = `${id}-${level.step}`;
            return (
              <li
                key={level.step}
                className={`${filled[i] ? "is-set" : ""}${shown === level.step ? " is-shown" : ""}` || undefined}
              >
                <span className="setup-radar-name" id={`${tip}-name`}>{name}</span>
                {value && (
                  <>
                    <Button
                      variant="link"
                      className="setup-radar-hit"
                      aria-labelledby={`${tip}-name`}
                      aria-describedby={tip}
                      onClick={() => setShown((open) => (open === level.step ? null : level.step))}
                      onBlur={() => setShown(null)}
                    />
                    <span className="setup-radar-tip" id={tip} role="tooltip">{value}</span>
                  </>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
