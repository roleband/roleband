import { useCallback, useEffect, useRef, useState } from "react";
import {
  picksHost,
  picksOnboardAccess,
  picksOnboardCarryOn,
  picksOnboardCount,
  picksOnboardFootnote,
  picksOnboardHeadline,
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
  picksOnboardSentence,
  picksOnboardSentenceConnected,
  picksOnboardStarting,
  picksOnboardStartingLead,
  picksOnboardStepArrive,
  picksOnboardStepSay,
} from "../../copy/gen/picks";
import { shellNavTopPicks } from "../../copy/gen/shell";
import { F } from "../../copy/runtime";
import { api, type AgentAccessState, type PicksState } from "../../api";
import { useMissionStats } from "../../context/MissionState";
import { useVisibleInterval } from "../../hooks/useVisibleInterval";
import {
  AccessLine,
  DotField,
  Glow,
  connectSelf,
  Invitation,
  PictureArrow,
  SayField,
  SayLabel,
  isHost,
  useAccessSwitch,
  DOTS,
} from "../../patterns/assistantInvite/AssistantInvite";
import { FieldLight } from "../../patterns/assistantInvite/FieldLight";
import type { FieldMood } from "../../patterns/assistantInvite/fieldWalk";
import { Onboarding } from "../../patterns/onboarding/Onboarding";
import { AssistantMark, Msg } from "../../ui";
import { latestCaller, setupView, type SetupView } from "./setupProgress";
import "./top-picks-onboarding.css";

/** How often onboarding reads what the conversation has saved, and whether
 *  an assistant has connected, while it is on screen. */
export const ONBOARD_POLL_MS = 3_000;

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
  const kind = useAccessSwitch(access);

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
            : <Glow />,
          status: <SetupStatus view={view} host={host} />,
        }}
        footnote={view.state === "reading" ? undefined : picksOnboardFootnote()}
      >
        <AccessLine access={access} kind={kind} onAccess={saved} line={picksOnboardAccess()} />
        {quiet && (
          <>
            <SayLabel>{picksOnboardCarryOn({ host: caller ?? "other" })}</SayLabel>
            <SayField text={picksOnboardSentenceConnected()} hosts={own ? [own] : []} />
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
      <Invitation
        access={access}
        kind={kind}
        onAccess={saved}
        sentence={picksOnboardSentence({ command: connectSelf(access) })}
        connected={picksOnboardSentenceConnected()}
        accessLine={picksOnboardAccess()}
      />
    </Onboarding>
  );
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

/** The few dots of the picture's field that are lit before anything is read. */
const LIT = new Set([27, 76, 113]);
/** Where the light holds his lantern while no role is read. */
const RESTS_AT = 110;

const MOOD: Record<SetupView["state"], FieldMood> = {
  first: "waits", starting: "asks", knowing: "asks", reading: "reads", quiet: "sleeps",
};

/** The dot being read. A run's roles are spread over the whole field. */
const dotRead = (read: number, total: number) => Math.min(DOTS - 1, Math.round((read / total) * DOTS));

/** Each dot's look while a run is read: those before the one being read are
 *  read and dim but the picks stay lit, the one being read is bright, the rest
 *  wait. */
function readDot(i: number, now: number, picks: readonly number[]): string | undefined {
  if (i === now) return "is-now";
  if (picks.includes(i)) return "is-lit";
  return i > now ? undefined : "is-read";
}

/** The dots of the picks found so far. One found while the screen is open is
 *  where the reading was; those from before it opened are spread over what was
 *  read, since the engine says how many there are and not which. `picks` is
 *  undefined while it is not known, and the dots keep their places. */
function usePickDots(picks: number | undefined, now: number): readonly number[] {
  const [dots, setDots] = useState<readonly number[] | null>(null);
  if (picks === undefined || picks === dots?.length) return dots ?? [];
  const next = dots === null || picks < dots.length
    ? Array.from({ length: picks }, (_, n) => Math.round(((n + 0.5) / picks) * now))
    : [...dots, ...Array.from({ length: picks - dots.length }, (_, n) => Math.max(0, now - 1 - n))];
  setDots(next);
  return next;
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
  const now = reading ? dotRead(reading.read, reading.total) : RESTS_AT;
  // A quiet run is not read here, and still has its picks.
  const picks = reading ? reading.picks : view?.state === "quiet" ? undefined : 0;
  const picked = usePickDots(picks, now);
  const card = useRef<HTMLDivElement>(null);
  const light = (
    <FieldLight
      mood={MOOD[view?.state ?? "first"]}
      dot={now}
      answered={view === undefined || view.state === "first" ? 0 : view.at}
      picks={picks}
      card={card}
    />
  );
  return (
    <div className="picks-picture">
      {reading ? (
        <DotField
          figure={F(reading.read)}
          caption={picksOnboardReadingCount({ total: reading.total })}
          dot={(i) => readDot(i, now, picked)}
        >
          {light}
        </DotField>
      ) : (
        <DotField
          figure={count > 0 ? F(count) : undefined}
          caption={picksOnboardCount({ count })}
          dot={(i) => (LIT.has(i) ? "is-lit" : undefined)}
        >
          {light}
        </DotField>
      )}
      <PictureArrow moving={moving} />
      <div ref={card} className={`picks-picture-card${reading ? " is-reading" : ""}`}>
        <div className="picks-picture-card-head" aria-hidden="true">
          <Glow />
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
          <span><Glow /><i className="picks-picture-bar is-more" /></span>
          <span><Glow /><i className="picks-picture-bar is-more-long" /></span>
        </div>
      </div>
    </div>
  );
}
