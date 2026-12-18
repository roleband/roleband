import { useState } from "react";
import type { ApplicationCard, ApplicationDetail } from "../../api";
import { recordDay } from "./recordDays";
import { HistoryClock, type RecordLine } from "./RecordTimeline";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { Button, Content, Msg } from "../../ui";
import {
  applicationsFactDays,
  applicationsFactDaysValue,
  applicationsPostingDue,
  applicationsPostingEnded,
  applicationsPostingHistoryInterview,
  applicationsPostingHistoryTitle,
  applicationsPostingInterview,
  applicationsPostingNextStep,
  applicationsPostingRow,
  applicationsPostingSinceToday,
  applicationsPostingStage,
  applicationsCardPriority,
  applicationsFactPriority,
  applicationsPriorityMenu,
} from "../../copy/gen/applications";
import { dueText } from "./DueBadge";
import { interviewWhen, isDated } from "./interviewWords";
import { CLOSED_STAGES, daysInStage, dueState, isMoving, stepDue } from "./board";
import { PRIORITY_LABEL, PRIORITY_STORED, priorityOf } from "./priority";
import { PriorityMark, PriorityMenu } from "./PriorityMark";
import { stageName } from "./StageLabel";
import { offeredSections, workspaceStage } from "./workspaceSections";
import { firstStepWords } from "./stepWords";

type History = Pick<ApplicationDetail, "stages_reached" | "interviews">;

/** Stages an application ends in without the person taking the role. */
const LOST: ReadonlySet<StageSlug> = new Set([...CLOSED_STAGES, "withdrawn", "declined"]);

/** The history: each stage at the moment it was last entered, and every
 *  interview held so far, an all-day one by its day. How long the
 *  application has stood in its stage is the row beside the clock, so the
 *  history holds only what happened. */
function historyLines(history: History, now: Date): RecordLine[] {
  const lines: RecordLine[] = history.stages_reached.map(({ stage, at }) => ({
    key: `stage-${stage}`,
    at,
    text: STAGE_LABEL[stage],
    words: STAGE_LABEL[stage],
    tone: LOST.has(stage) ? "is-closed" : undefined,
  }));
  for (const interview of history.interviews) {
    if (!isDated(interview) || interview.outcome === "cancelled" || new Date(interview.scheduled_at) > now) continue;
    lines.push({
      key: `interview-${interview.id}`,
      at: interview.scheduled_at,
      allDay: interview.all_day,
      text: <Msg of={applicationsPostingHistoryInterview} elems={{ label: <Content text={interview.label} /> }} />,
      words: applicationsPostingHistoryInterview({ label: interview.label }),
    });
  }
  return lines;
}

/** The priority, set in place from its menu. */
function PriorityPick({ card, onPick }: { card: ApplicationCard; onPick: (stored: number) => void }) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const level = priorityOf(card);
  return (
    <>
      <Button
        ref={setAnchor}
        variant="ghost"
        size="sm"
        className="jd-pipeline-pick"
        aria-label={applicationsCardPriority({ level: PRIORITY_LABEL[level]() })}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
      >
        <PriorityMark level={level} />
        {PRIORITY_LABEL[level]()}
      </Button>
      <PriorityMenu
        current={level}
        label={applicationsPriorityMenu({ title: card.title })}
        anchor={anchor}
        isOpen={open}
        onClose={() => setOpen(false)}
        onPick={(picked) => {
          setOpen(false);
          onPick(PRIORITY_STORED[picked]);
        }}
      />
    </>
  );
}

/**
 * Where the posting's role stands in the pipeline, always in view above its
 * Details: the stage and its priority; how long it has stood there, with the
 * application's history on demand; and what waits: when the next interview
 * is, the next step, and the day that step is due. The rows are read, apart
 * from the priority, which is set here: the bar's stage button is where the
 * stage is changed. A row shows only when it has something to say. On the
 * Workspace the next step and its day are the main column's, and so are the
 * interviews at a stage whose Workspace lists them, so they are not repeated
 * here. An ended application says how and when it ended, and
 * nothing waits.
 */
export function PipelineSection({ card, history, now, column, workspace = false, onPriority }: {
  card: ApplicationCard;
  history: History;
  now: Date;
  /** The side column the history opens across. */
  column: HTMLElement | null;
  /** The Workspace is on screen beside the section. */
  workspace?: boolean;
  /** Sets the priority, as stored. */
  onPriority: (priority: number) => void;
}) {
  const moving = isMoving(card);
  const stage = stageName(card);
  const days = daysInStage(card, now);
  const roundsBeside = workspace && offeredSections(workspaceStage(card)).includes("interviews");
  const interview = moving && !roundsBeside ? card.next_interview : null;
  const first = firstStepWords(card);
  const step = moving && !workspace && first ? first : null;
  const due = step ? stepDue(card) : null;
  const historyButton = (
    <HistoryClock title={applicationsPostingHistoryTitle()} column={column} now={now} lines={() => historyLines(history, now)} />
  );

  return (
    <>
      <div className="section-title">{applicationsPostingRow()}</div>
      <dl className="kv jd-pipeline-facts">
        <dt>{applicationsPostingStage()}</dt>
        <dd>{stage}</dd>
        {moving && (
          <>
            <dt>{applicationsFactPriority()}</dt>
            <dd className="jd-listed"><PriorityPick card={card} onPick={onPriority} /></dd>
          </>
        )}
        {moving && days != null && (
          <>
            <dt>{applicationsFactDays()}</dt>
            <dd className="jd-listed">
              <span>{days >= 1 ? applicationsFactDaysValue({ days }) : applicationsPostingSinceToday()}</span>
              {historyButton}
            </dd>
          </>
        )}
        {!moving && card.stage_since && (
          <>
            <dt>{applicationsPostingEnded()}</dt>
            <dd className="jd-listed">
              <span>{recordDay(card.stage_since, now)}</span>
              {historyButton}
            </dd>
          </>
        )}
        {interview && (
          <>
            <dt>{applicationsPostingInterview()}</dt>
            <dd>{interviewWhen(interview, now)}</dd>
          </>
        )}
        {step && (
          <>
            <dt>{applicationsPostingNextStep()}</dt>
            <dd><Content text={step} /></dd>
          </>
        )}
        {due && (
          <>
            <dt>{applicationsPostingDue()}</dt>
            <dd className={dueState(due, now) === "overdue" ? "jd-pipeline-late" : undefined}>{dueText(due, now, { bare: true })}</dd>
          </>
        )}
      </dl>
    </>
  );
}
