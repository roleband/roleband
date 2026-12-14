import type { ApplicationCard } from "../../api";
import { applicationsInterviewCalendar, applicationsInterviewCalendarLabel } from "../../copy/gen/applications";
import { Button, Icon } from "../../ui";
import { interviewCalendar, interviewCalendarName, saveCalendarFile, type CalendarRound } from "./interviewCalendar";
import { isDated } from "./interviewWords";

/** Saves one round to come as a file the person's calendar app imports. A
 *  row's own tool: its glyph, named for a pointer that rests on it and for
 *  assistive technology. A round with no date yet has nothing to save. */
export function AddToCalendar({ interview, role }: {
  interview: CalendarRound;
  role: Pick<ApplicationCard, "job_id" | "company" | "title">;
}) {
  if (!isDated(interview)) return null;
  return (
    <Button
      variant="icon"
      size="sm"
      className="app-row-tool app-calendar-tool"
      title={applicationsInterviewCalendar()}
      aria-label={applicationsInterviewCalendarLabel({ label: interview.label })}
      onClick={() => saveCalendarFile(
        interviewCalendarName(interview, role),
        interviewCalendar(interview, role, window.location.origin, new Date()),
      )}
    >
      <Icon name="calendar" size={14} />
    </Button>
  );
}
