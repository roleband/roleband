## Application pipeline (features/applications). The card's noun is
## application once the pipeline frame is set; the role's stages are the
## taxonomy's stage names.

## The board
# kind=heading
applications-board-load-failed = Couldn't load your pipeline
# kind=aria note="A pointer-only button at the board's left edge; scrolls one column back"
applications-board-scroll-back = Show earlier columns
# kind=aria note="A pointer-only button at the board's right edge; scrolls one column on"
applications-board-scroll-on = Show later columns
# kind=name note="The column of the endings the person chose: Accepted, Declined, Withdrawn"
applications-column-decided = Decided
# kind=name note="The column of the endings the company or the world decided: Rejected, Role closed"
applications-column-closed = Rejected or closed
# kind=status note="A column's count while filters are on: how many of its applications match"
applications-column-count-of = { $count } of { $total }
# kind=empty note="Any pipeline view whose filters leave nothing: the List, Up next, or every column of the Board. Reset all follows it"
applications-no-matches = Nothing matches these filters.
# kind=heading note="Any pipeline view while nothing is saved or pursued"
applications-empty = Nothing in your pipeline yet
# kind=sentence note="Under the empty pipeline's heading: the way a role comes in"
applications-empty-hint = Save a role on your radar to add it here.
# kind=link note="Under the empty pipeline: opens Radar"
applications-empty-radar = Open Radar
# kind=aria note="Opens one column's menu"
applications-column-menu = { $column } column options
# kind=button
applications-column-hide = Hide column
# kind=tooltip note="Why Hide column is off: the board always shows one column"
applications-column-hide-last = One column always stays on the board

## Each view's toolbar, over the board and over Up next
# kind=aria
applications-search-label = Search applications by company or title
# kind=tooltip note="The search field's placeholder"
applications-search-placeholder = Search company or title…
# kind=button note="Beside the search while filtering: keep every card and fade the rest instead of hiding them"
applications-filter-highlight-instead = Highlight instead
# kind=button note="Clears the search and every quick filter"
applications-filter-reset = Reset all
# kind=aria note="A chip for one quick filter that is on; pressing it turns the filter off"
applications-filter-remove = Remove the filter { $filter }
# kind=aria
applications-filter-menu = Filter applications
# kind=heading
applications-filter-quick = Quick filters
# kind=label note="A quick filter: a next step whose day has passed"
applications-quick-overdue = Overdue
# kind=label note="A quick filter: a next step or interview within the next seven days"
applications-quick-due-week = Due in 7 days
# kind=label note="A quick filter: past Considering, with no next step and no interview"
applications-quick-needs-next = Needs a next step
# kind=label note="A quick filter: applied or interviewing, and no contact with the company for longer than the stage expects. A card it finds says the same words, then the days: Gone quiet 37d"
applications-quick-quiet = Gone quiet
# kind=label note="A quick filter: researching or holding an offer, and the person has not touched the role for longer than the stage expects. A card it finds says the same word, then the days: Stalled 19d"
applications-quick-stalled = Stalled
# kind=label note="A quick filter: the roles at Urgent or High priority"
applications-quick-high-priority = High priority
# kind=heading note="The filter menu's last group: what an application that does not match does"
applications-filter-while = While filtering
# kind=label
applications-mode-only = Show only matches
# kind=sentence note="Under Show only matches in the filter menu"
applications-mode-only-hint = What doesn't match leaves the view.
# kind=label
applications-mode-highlight = Highlight matches
# kind=sentence note="Under Highlight matches in the filter menu"
applications-mode-highlight-hint = Everything stays, and what doesn't match fades.
# kind=button note="Opens the column menu; also the menu's name"
applications-columns = Columns
# kind=aria note="The column menu's opener while columns are hidden; the button itself shows an eye icon and the number"
applications-columns-hidden = Columns, { $count } hidden
# kind=heading
applications-columns-show = Show columns
# kind=button
applications-columns-show-all = Show all columns

## A card
# kind=aria
applications-card-actions = Move or change { $title }
# kind=status note="The card's due field when the next interview is the sooner date. $offset is days from today; $date is a formatted day"
applications-card-due-interview = { $offset ->
        [0] Interview today
        [1] Interview tomorrow
       *[other] Interview { $date }
    }
# kind=status note="The card's due field when the next step's due date is the sooner date. $offset is days from today; $date is a formatted day"
applications-card-due-step = { $offset ->
        [0] Due today
        [1] Due tomorrow
       *[other] Due { $date }
    }
# kind=status
applications-card-overdue = { $days ->
        [one] 1 day overdue
       *[other] { $days } days overdue
    }
# kind=status note="Under the pointer on Gone quiet: the day of the last contact with the company. $date is a formatted day"
applications-card-last-contact = Last contact { $date }
# kind=status note="Under the pointer on Stalled: the day the person last did anything to the role. $date is a formatted day"
applications-card-last-touched = Last touched { $date }
# kind=status note="When a timed interview is, on a card: $day is applications-posting-due-day, $time a clock time. Tomorrow, 2:30 PM"
applications-card-day-time = { $day }, { $time }
# kind=status note="After a round that took place with no outcome yet, on an Interviewing card"
applications-card-ask-outcome = How did it go?
# kind=status note="After Gone quiet or Stalled on a card, in the space of a few letters: the days it has lasted. 37d"
applications-card-age = { $days }d
# kind=status note="In the list a card's calendar opens: when a round is, then how it is held or what it asks. Today, 4:47 PM · Video"
applications-card-when-detail = { $when } · { $detail }
# kind=aria note="A card's next step as a screen reader hears it. $step is the step, as the person wrote it; $when its day, or how late it is: 2 days overdue"
applications-card-step-spoken = Next step: { $step }, { $when }
# kind=aria note="A card's interview as a screen reader hears it. $label is the round's name, $when its day and time, or that it has no day yet"
applications-card-round-spoken = Interview: { $label }, { $when }
# kind=aria note="A round that took place with no outcome yet, as a screen reader hears it on its card. $label is the round's name, $day its day"
applications-card-round-ask-spoken = Interview: { $label }, { $day }. How did it go?
# kind=label note="The company took the posting down while the application is on the board"
applications-card-posting-closed = Posting closed
# kind=label note="The company changed careers pages and lists the role on the new one"
applications-card-posting-moved = Moved
# kind=label note="The company changed careers pages; a role of the same title is on the new one, and may be this one"
applications-card-posting-maybe-moved = May have moved
# kind=aria note="A card's priority mark; $level is No priority, Urgent, High, Medium or Low"
applications-card-priority = Priority: { $level }
## Priority levels, as the person names them
# kind=label
applications-priority-none = No priority
# kind=label
applications-priority-urgent = Urgent
# kind=label same-as=notifications-notification-filters-high
applications-priority-high = High
# kind=label
applications-priority-medium = Medium
# kind=label
applications-priority-low = Low
# kind=aria note="The priority menu of one role; $title is the role's title"
applications-priority-menu = Priority of { $title }
# kind=status note="On a card in Decided or Closed: the ending, then the stage it ended at, such as Withdrawn at Interviewing"
applications-card-ended = { $ending } at { $stage }

## A card's menu
# kind=aria
applications-menu-label = Move { $title }
# kind=label
applications-menu-move-to = Move to
# kind=aria note="A stage menu's group of endings, named for screen readers and not shown: Withdrawn, Rejected, Role closed"
applications-menu-endings = Endings
# kind=button note="On every role in the pipeline: takes it out at any stage; what it holds is kept, and saving it again brings it back"
applications-menu-remove = Remove from pipeline

## A move, said after it lands
# kind=toast
applications-moved = Moved { $title } to { $stage }
# kind=toast note="A move into a column the board hides: $column is that column's name"
applications-moved-hidden = Moved { $title } to { $stage }. The { $column } column is hidden.
# kind=button
applications-move-undo = Undo
# kind=toast
applications-move-failed = Couldn't move { $title }. Try again.
# kind=toast
applications-undo-failed = Couldn't move { $title } back. Try again.
# kind=toast
applications-removed = Removed { $title } from your pipeline
# kind=toast
applications-remove-failed = Couldn't remove { $title }. Try again.

## Moving into Interviewing asks when the interview is
# kind=heading
applications-interview-title = When is the interview?
# kind=label note="Names the role an interview belongs to, above the form, when adding, editing or moving into Interviewing"
applications-interview-for = { $title } at { $company }
# kind=label same-as=applications-next-interview-meta note="The summary line: a day and a time"
applications-interview-when-timed = { $date } · { $time }
# kind=heading note="The summary line: a day with no time yet"
applications-interview-when-day = { $date } · no time yet
# kind=label note="Under the month and the times; zone is the reader's own, by name"
applications-interview-zone = Times in { $zone }
# kind=label note="The first choice in the list of times"
applications-interview-no-time = No time yet
# kind=aria note="Names the list of quarter hours"
applications-interview-times = Times
# kind=error next=none note="The message is itself the way out"
applications-interview-time-invalid = Type a time like { $example }.
# kind=error next=none note="The message is itself the way out"
applications-interview-day-missing = Pick the day of the interview.
# kind=label note="Heads the round, the format and the link, which may be left empty"
applications-interview-optional = Optional
# kind=label
applications-interview-round-recruiter = Recruiter screen
# kind=label
applications-interview-round-hiring-manager = Hiring manager
# kind=label
applications-interview-round-technical = Technical
# kind=label
applications-interview-round-panel = Panel
# kind=label
applications-interview-round-final = Final round
# kind=label
applications-interview-round = Round
# kind=aria note="The plus after the common rounds, which opens a field to name another"
applications-interview-round-add = Name another round
# kind=label note="The field the plus opens, in the row of rounds"
applications-interview-round-name = Round name
# kind=label note="The round's name when the person names none"
applications-interview-default-label = Interview
# kind=label
applications-interview-time = Time
# kind=label
applications-interview-format = Format
# kind=label
applications-interview-format-video = Video
# kind=label
applications-interview-format-phone = Phone
# kind=label
applications-interview-format-onsite = On-site
# kind=label
applications-interview-link = Meeting link
# kind=label
applications-interview-link-placeholder = Paste the meeting link
# kind=error next=none note="Under the meeting link when it has no http:// or https://; the message is itself the way out"
applications-interview-link-invalid = Paste the whole link, starting with https://.
# kind=button
applications-interview-cancel = Cancel
# kind=button
applications-interview-submit = Move to { $stage }
# kind=heading
applications-interview-add-title = Add an interview
# kind=heading
applications-interview-edit-title = Edit the interview
# kind=button
applications-interview-edit-submit = Save interview
# kind=button
applications-interview-delete = Delete interview
# kind=label
applications-interview-outcome = Outcome
# kind=label note="No outcome recorded yet"
applications-interview-outcome-none = Not yet
# kind=label
applications-interview-outcome-passed = Passed
# kind=label
applications-interview-outcome-not-passed = Didn't pass
# kind=label
applications-interview-outcome-cancelled = Cancelled
# kind=label
applications-interview-notes = Notes
# kind=label note="First line of the outline a coming interview's notes start with, the person writes under it: the people they will speak to"
applications-interview-prompt-people = Who you'll meet
# kind=label note="Second line of that outline: what the person wants to ask them"
applications-interview-prompt-questions = Questions to ask
# kind=label note="Third line of that outline: what the person wants them to remember"
applications-interview-prompt-points = Points to make
# kind=link note="Under a coming interview with no notes, in the Workspace: opens the interview's notes, which start with these three lines to write under"
applications-ws-round-prepare = Who you'll meet, questions to ask, points to make
# kind=error note="In the interview form beside Save when its save failed; the form keeps what was typed"
applications-interview-failed = Couldn't save the interview. Try again.
# kind=button note="On a coming interview in the Workspace: saves a calendar file for the round, for the person's calendar app to import"
applications-interview-calendar = Add to calendar
# kind=aria note="The Add to calendar button of one round. $label is the round's name"
applications-interview-calendar-label = Add { $label } to your calendar
# kind=label note="The event's title in the person's calendar app. $label is the round's name, $company the employer"
applications-interview-calendar-title = { $label } with { $company }
# kind=toast
applications-interview-delete-failed = Couldn't delete the interview. Try again.
# kind=label note="Asked in the interview form's actions before an interview is deleted"
applications-interview-delete-confirm = Delete this interview?

## An application's rounds, in order, each with its own preparation
# kind=label note="A round with no day yet, where its day and time would stand: the form's summary line, the round in the Workspace, its card"
applications-round-no-date = No day yet
# kind=button note="Under a role's interviews in the Workspace, opens and folds the rounds that are over, the newest first; $count is how many"
applications-ws-interviews-past = { $count } past
# kind=aria note="Names the checklist under one round to come. $label is the round's name"
applications-round-prep = Preparation for { $label }
# kind=aria note="One item of a round's checklist, a toggle that is pressed once the item is prepared. $item is the item's words"
applications-round-prep-tick = Prepared: { $item }
# kind=label note="A checklist item for a skill the posting asks for: an example of the person's own work with it. $skill is the skill's name"
applications-prep-skill = Your work with { $skill }
# kind=label note="A checklist item: the role's comp band at the posting's level and place, as the role's page shows it. $band is that figure"
applications-prep-pay = Comp band: { $band }
# kind=link note="A checklist item that opens the company's page: what it does, its size, how it pays. $company is the employer"
applications-prep-company = Read up on { $company }

## The pipeline's tabs
# kind=aria
applications-tabs-label = Pipeline views

## The List: the backlog, every role still in Considering, as a row of a table
# kind=label note="The List's column of the next interview or next step, and when it is due"
applications-list-head-next = Next step
# kind=label note="The List's last column, read to screen readers only: Hide, Compare, Save and the row's moves"
applications-list-head-actions = Actions
# kind=heading note="The List when roles are saved but none is still in Considering: work has started on every one"
applications-list-clear = Nothing waiting to start
# kind=link note="Under the cleared List: opens the Board, where the roles under way are"
applications-list-clear-board = See the roles under way on the Board
# kind=toast note="A row's Hide took the role off the pipeline" same-as=compare-use-compare-controller-hidden
applications-list-hidden = Hidden · { $title }
# kind=button note="A column header's menu: the column trades places with the one shown before it"
applications-list-column-left = Move left
# kind=button note="A column header's menu: the column trades places with the one shown after it"
applications-list-column-right = Move right
# kind=button note="The Columns menu: back to the first order and the first hidden set"
applications-list-columns-reset = Reset columns

## Up next: interviews and dated next steps, by day
# kind=heading
applications-upnext-overdue = Overdue
# kind=heading note="A day's heading. $offset is days from today; $date is a formatted day"
applications-upnext-day = { $offset ->
        [0] Today
        [1] Tomorrow
       *[other] { $date }
    }
# kind=label note="$label is the round's name, as the person wrote it"
applications-upnext-interview = Interview: { $label }
# kind=label note="$step is the next step, as the person wrote it"
applications-upnext-step = Next step: { $step }
# kind=label note="When a next step that is not overdue falls due: a step is due by the end of its day"
applications-upnext-step-when = By end of day
# kind=empty
applications-upnext-empty = Nothing is due. Set a next step or add an interview on an application, and it shows here.
# kind=label note="An all-day round, under its day's heading in Up next, and in place of the time in a history's row"
applications-upnext-all-day = All day
# kind=aria note="The round button that marks a next step done; $step is the step, as the person wrote it"
applications-upnext-done-label = Mark done: { $step }
# kind=toast note="A next step was marked done from Up next; $step is the step, as the person wrote it"
applications-upnext-done = Done · { $step }
# kind=heading note="The group of rounds that took place and wait for their outcome; each row in it asks how it went"
applications-upnext-outcome = Past interviews
# kind=aria note="The three outcome buttons of one round; $label is the round's name"
applications-upnext-outcome-label = Outcome of { $label }
# kind=toast note="A round's outcome was set from Up next; $label is the round's name, $outcome is Passed, Didn't pass or Cancelled"
applications-upnext-outcome-set = { $label }: { $outcome }
# kind=toast
applications-upnext-undo-failed = Couldn't undo that change to { $title }. Try again.
# kind=aria note="The month calendar beside Up next"
applications-month-label = Calendar
# kind=aria
applications-month-prev = Previous month
# kind=aria
applications-month-next = Next month
# kind=button note="Brings the calendar back to this month and picks today"
applications-month-today = Today
# kind=label note="A day's count of interview rounds, in a day's description and the legend"
applications-month-interviews = { $count ->
        [one] 1 interview
       *[other] { $count } interviews
    }
# kind=label note="A day's count of dated next steps, in a day's description"
applications-month-steps = { $count ->
        [one] 1 next step
       *[other] { $count } next steps
    }
# kind=aria note="A day in the calendar. $date is the formatted day; $summary lists what falls on it, applications-month-interviews and applications-month-steps"
applications-month-day = { $date }: { $summary }
# kind=label note="The legend's mark for an interview round" same-as=applications-interview-default-label
applications-month-legend-interview = Interview
# kind=label note="The legend's mark for a dated next step" same-as=applications-list-head-next
applications-month-legend-step = Next step
# kind=empty note="Under the calendar, for a picked day with nothing on it"
applications-month-day-empty = Nothing on this day.
# kind=heading
applications-month-failed = Couldn't load the calendar

## One application's page
# kind=aria
applications-stage-menu-label = Change the stage of { $title }
# kind=aria note="The saved star in a posting's bar, which opens the stage menu"
applications-stage-star = { $stage }: change the stage
# kind=toast
applications-change-failed = Couldn't save that change to { $title }. Try again.
# kind=toast note="Ticking Review your CV was refused: another draft took the place of the one the page was read with, or it was discarded"
applications-cv-changed = The CV for { $title } has changed. Review it before you mark this done.

## The posting's own state, whatever stage the role is at
# kind=status note="A closed posting, counted from the day it closed"
applications-posting-closed = The posting closed { $ago }.
# kind=status note="A closed posting whose closing day was never recorded"
applications-posting-closed-undated = The posting is closed.
# kind=status note="The company changed careers pages and lists the role on the new one. Stands where the closing would"
applications-posting-moved = This role moved to the company's new careers page.
# kind=status note="As above, when only the title says it is the same role"
applications-posting-moved-unsure = This role may have moved to the company's new careers page.
# kind=link note="Beside the line that a role moved: opens the role on the new page"
applications-open-moved = Open the new posting

## Where the posting's history crosses the application's
# kind=status
applications-crossing-reopened = { $days ->
        [0] The posting was reposted on the day you applied.
        [one] The posting was reposted 1 day after you applied.
       *[other] The posting was reposted { $days } days after you applied.
    }
# kind=status
applications-crossing-pay = { $days ->
        [0] The posted range changed on the day you applied.
        [one] The posted range changed 1 day after you applied.
       *[other] The posted range changed { $days } days after you applied.
    }
# kind=aria
applications-crossing-dismiss = Dismiss

## Next: the next interview and the next step
# kind=empty
applications-next-interview-none = No interview booked.
# kind=label note="An all-day interview's day"
applications-next-interview-all-day = { $date }, all day
# kind=label note="A day and a clock time: a timed interview's, when a past round was held, and when a CV or letter was kept or sent, in its reader's head. Dec 18, 4:10 PM"
applications-next-interview-at = { $date }, { $time }
# kind=label same-as=applications-interview-when-timed note="When an interview is, then its format"
applications-next-interview-meta = { $when } · { $format }
# kind=button note="Opens the interview's meeting link"
applications-next-interview-join = Join
# kind=aria
applications-next-interview-join-label = Join { $label }
# kind=button
applications-next-save = Save step

## Notes
# kind=heading
applications-notes-title = Notes
# kind=aria
applications-notes-label = Notes

## Activity: comments and recorded changes
# kind=status note="A recorded change: the role was saved into the pipeline"
applications-feed-added = Added to the pipeline
# kind=status
applications-feed-added-at = Added at { $stage }
# kind=status
applications-feed-moved = Moved to { $stage }
# kind=status note="A recorded change: the person took back a stage move, and the role stands where it stood; $stage is the stage the move had put it in"
applications-feed-undone = Undid the move to { $stage }
# kind=status note="A recorded change: the person took the role out of the pipeline, keeping what it holds; $stage is the stage it was at"
applications-feed-removed = Removed from the pipeline at { $stage }
# kind=status note="A recorded change: the role was saved again after it was taken out of the pipeline, and came back at Considering"
applications-feed-returned = Back in the pipeline
# kind=status note="A recorded change: the removal was undone, and the role came back at the stage it left; $stage is that stage"
applications-feed-restored = Back in the pipeline at { $stage }
# kind=status
applications-feed-priority = Priority changed
# kind=status
applications-feed-notes = Notes edited
# kind=status
applications-feed-next-step = Next step changed
# kind=status note="A recorded change: a next step was added; $step is the step, as the person wrote it"
applications-feed-step-added = Next step added: { $step }
# kind=status note="A recorded change: a next step's words or day changed; $step is the step after the change"
applications-feed-step-edited = Next step changed: { $step }
# kind=status note="A recorded change: a next step was ticked done; $step is the step"
applications-feed-step-done = Done: { $step }
# kind=status note="A recorded change: a next step ticked done was opened again; $step is the step"
applications-feed-step-reopened = Next step opened again: { $step }
# kind=status note="A recorded change: a next step was removed; $step is the step"
applications-feed-step-removed = Next step removed: { $step }
# kind=status note="A recorded change: the person kept a CV they made with the role; $file is its file name"
applications-feed-cv-added = CV added: { $file }
# kind=status note="A recorded change: the CV was marked sent, by the person or by their move that applied; $file is its file name"
applications-feed-cv-sent = CV marked sent: { $file }
# kind=status note="A recorded change: the person took back the CV's sent mark; $file is its file name"
applications-feed-cv-unsent = CV marked not sent: { $file }
# kind=status note="A recorded change: the person discarded the CV; $file is the name the file had"
applications-feed-cv-discarded = CV discarded: { $file }
# kind=status note="A recorded change: the person put another CV in place of the one waiting to be sent; $file is the new file's name"
applications-feed-cv-replaced = CV replaced: { $file }
# kind=status note="A recorded change: the person's assistant put a CV it made on the role for them to review; $file is its file name"
applications-feed-cv-drafted = CV drafted: { $file }
# kind=status note="A recorded change: the person chose the CV their assistant made as the one to send; $file is its file name"
applications-feed-cv-chosen = CV chosen: { $file }
# kind=status note="A recorded change: the person took that choice back, so the CV waits for their review again; $file is its file name"
applications-feed-cv-unchosen = CV back to review: { $file }
# kind=status note="A recorded change: the person kept a cover letter they wrote with the role; $file is its file name"
applications-feed-letter-added = Cover letter added: { $file }
# kind=status note="A recorded change: the person put another cover letter in place of the one waiting to be sent; $file is the new file's name"
applications-feed-letter-replaced = Cover letter replaced: { $file }
# kind=status note="A recorded change: the cover letter was marked sent, by the person or by their move that applied; $file is its file name"
applications-feed-letter-sent = Cover letter marked sent: { $file }
# kind=status note="A recorded change: the person took back the cover letter's sent mark; $file is its file name"
applications-feed-letter-unsent = Cover letter marked not sent: { $file }
# kind=status note="A recorded change: the person discarded the cover letter; $file is the name the file had"
applications-feed-letter-discarded = Cover letter discarded: { $file }
# kind=status note="A recorded change with no field this page names"
applications-feed-updated = Updated
# kind=label note="After a recorded change an agent made"
applications-feed-by-agent = by an assistant app
# kind=status note="A recorded change: a round was added from a proposal the person accepted; $label is the round's name"
applications-feed-round-added = Round added: { $label }
# kind=status note="A recorded change: a round's date changed, from the person's calendar or a proposal they accepted; $label is the round's name"
applications-feed-round-dated = Round moved: { $label }
# kind=status note="A recorded change: a round was cancelled, in the person's calendar or by a proposal they accepted; $label is the round's name"
applications-feed-round-cancelled = Round cancelled: { $label }
# kind=label note="After a recorded change the person's calendar made"
applications-feed-from-calendar = from your calendar
# kind=label note="After a recorded change the person accepted from a recruiter's mail their assistant read"
applications-feed-from-mail = from a recruiter's mail
# kind=aria note="Names the menu a month divider opens, which moves the feed to another point in the application's history"
applications-feed-jump-label = Jump to
# kind=aria note="A month divider in the feed. $month is the month's name, already formatted"
applications-feed-jump-month = { $month }, jump to another point
# kind=label note="Jump menu: the newest entry of the feed"
applications-feed-jump-recent = Most recent
# kind=label note="Jump menu: the entry nearest the day the application moved to Applied"
applications-feed-jump-applied = When you applied
# kind=label note="Jump menu: the entry nearest the first interview that took place"
applications-feed-jump-interview = First interview
# kind=label note="Jump menu: the entry nearest the day the application moved to Offer"
applications-feed-jump-offer = The offer
# kind=label note="Jump menu: the oldest entry of the feed"
applications-feed-jump-beginning = The beginning
# kind=status note="Beside a month in the jump menu: how many comments it holds"
applications-feed-jump-comments = { $count ->
        [one] 1 comment
       *[other] { $count } comments
    }
# kind=aria
applications-comment-label = Comment
# kind=label
applications-comment-author-you = You
# kind=label
applications-comment-author-agent = Assistant app
# kind=label note="After a comment that was changed after it was posted"
applications-comment-edited = Edited
# kind=aria
applications-comment-edit = Edit comment
# kind=aria
applications-comment-delete-label = Delete comment
# kind=label
applications-comment-delete-confirm = Delete this comment?
# kind=button
applications-comment-delete = Delete
# kind=button
applications-comment-save = Save
# kind=toast
applications-comment-failed = Couldn't save your comment. Try again.
# kind=toast
applications-comment-delete-failed = Couldn't delete that comment. Try again.

## The page's right column
# kind=heading
applications-facts-posting = Posting
# kind=heading
applications-facts-interviews = Interviews
# kind=label
applications-fact-priority = Priority
# kind=label
applications-fact-days = In this stage
# kind=label note="How long the application has been in its stage, beside In this stage"
applications-fact-days-value = { $days ->
        [one] 1 day
       *[other] { $days } days
    }
# kind=label
applications-fact-starred = Saved
# kind=label
applications-fact-last-activity = Last activity
# kind=label
applications-fact-pay = Posted range
# kind=label
applications-fact-pay-none = Not posted
# kind=label
applications-fact-level = Level
# kind=button note="Opens the full posting over the page"
applications-read-posting = Read the posting
# kind=button
applications-interview-add = Add interview
# kind=aria
applications-interview-edit-label = Edit { $label }

## The posting's Pipeline section, above its Details
# kind=heading note="The section of a role in the pipeline, on its posting: where the application stands and what waits"
applications-posting-row = Pipeline
# kind=label note="Pipeline row: the application's stage, a link to the application"
applications-posting-stage = Stage
# kind=aria note="The Stage row's value in a posting's Pipeline block, which opens the stage menu: Stage: Interviewing"
applications-posting-stage-pick = Stage: { $stage }
# kind=label note="Pipeline row value for an application moved into its stage today, in place of a count of days"
applications-posting-since-today = Since today
# kind=label note="Pipeline row of an ended application: the day it ended"
applications-posting-ended = Ended
# kind=label same-as=applications-month-legend-interview note="Pipeline row: when the next interview is"
applications-posting-interview = Interview
# kind=label same-as=applications-month-legend-step note="Pipeline row: the next step"
applications-posting-next-step = Next step
# kind=label note="Pipeline row: the day the next step is due, shown only when a due date is set"
applications-posting-due = Due
# kind=status note="Value of the Pipeline section's Due row. $offset is days from today; $date is a formatted day"
applications-posting-due-day = { $offset ->
        [0] Today
        [1] Tomorrow
       *[other] { $date }
    }
# kind=heading note="Title of the application's history: when it reached each stage, and its interviews"
applications-posting-history-title = Application history
# kind=label note="A line in the application's history: an interview, by its round; $label is the round the person named"
applications-posting-history-interview = { $label } interview

## The role page: its tabs, title and side column
## The workspace: the stage's fixed sections and the free notes page
# kind=heading note="In the Workspace tab when the role's application could not be read; Try again follows"
applications-ws-load-failed = Couldn't load the workspace
# kind=heading
applications-ws-next = Next steps
# kind=label note="The empty next step: an input the person types the step into"
applications-ws-next-add = Add a next step
# kind=aria note="Edits the next step's words in place; $step is the step"
applications-ws-next-edit = Edit the next step: { $step }
# kind=label same-as=applications-posting-due note="Before the next step's day field"
applications-ws-next-due = Due
# kind=status note="In a next step's day field when the step has no day; the field opens a month to pick one"
applications-ws-next-due-none = No day yet
# kind=button note="Under the month a next step's day is picked from, and in the interview form beside the zone: takes the day (and an interview's time) away"
applications-ws-next-due-clear = Clear the day
# kind=button note="In a next step's edit, takes the step off the list with nothing kept, for one added by mistake"
applications-ws-next-remove = Remove
# kind=button note="Under the next steps, opens and folds the list of steps already done; $count is how many"
applications-ws-next-done-fold = { $count } done
# kind=aria note="Takes a step that is done off the role for good; $step is the step"
applications-ws-next-delete-label = Delete the step: { $step }
# kind=label
applications-ws-next-delete-confirm = Delete this step?
# kind=button same-as=applications-comment-delete
applications-ws-next-delete = Delete
# kind=sentence note="The notes page's hint while it is empty; / opens the menu of headings, lists and checklists"
applications-ws-notes-hint = Write what you know and who you met. Type / for headings, lists and checklists.
# kind=sentence note="Under the notes page while it is longer than can be kept; $over is how many characters past the limit. Nothing is saved until it is shorter"
applications-notes-too-long = Not saved: { $over } characters over the limit.
# kind=sentence note="Under the notes page after a paste or a drop carried pictures the notes cannot keep, such as a screenshot; $count is how many. A picture on the web is kept as a link instead and is not counted"
applications-notes-pictures-left-out = { $count ->
        [one] The picture was left out: notes keep text and links.
       *[other] { $count } pictures were left out: notes keep text and links.
    }
# kind=label note="Names the link a pasted web picture with no description of its own becomes in the notes"
applications-notes-picture = Picture
# kind=status note="Under the notes page after notes written elsewhere (the person's assistant, another window) arrived while this page was being written; the two were put together and saved, keeping every line of each"
applications-notes-merged = These notes were also changed elsewhere. Both versions are kept.
# kind=button note="Under the notes page: opens the notes as each earlier writing session left them, to put one back"
applications-notes-versions = Earlier versions
# kind=status note="In the list of the notes' earlier versions while it is read"
applications-notes-versions-loading = Reading the earlier versions…
# kind=sentence note="In the list of the notes' earlier versions when there is none: the notes were written in one sitting, or never"
applications-notes-versions-none = None yet. A version is kept each time you come back to write.
# kind=error note="The list of the notes' earlier versions could not be read"
applications-notes-versions-failed = The earlier versions could not be read. Try again.
# kind=button note="Beside one earlier version of the notes: puts it back on the page, replacing what is there; the editor's undo brings the page back"
applications-notes-version-put-back = Put back
# kind=aria note="Names the Put back button of one earlier version; $when is its date and time"
applications-notes-version-put-back-label = Put back the version from { $when }
# kind=status note="Under the notes page after an earlier version was put back; $when is its date and time. Undo in the editor brings the page as it was"
applications-notes-version-back = The version from { $when } is back. Undo brings the page as it was.
# kind=aria note="The menu a / in the notes opens: the kinds of block it can put on the page"
applications-notes-blocks = Blocks
# kind=label note="A notes block: plain text"
applications-notes-block-text = Text
# kind=label note="A notes block: a heading; $level is 1, 2 or 3, its size"
applications-notes-block-heading = Heading { $level }
# kind=label note="A notes block: a list with a dot before each line"
applications-notes-block-bullets = Bulleted list
# kind=label note="A notes block: a list numbered 1, 2, 3"
applications-notes-block-numbers = Numbered list
# kind=label note="A notes block: a list of lines each with a box to tick"
applications-notes-block-checklist = Checklist
# kind=label note="A notes block: a quotation set in from the text"
applications-notes-block-quote = Quote
# kind=label note="A notes block: a line across the page"
applications-notes-block-divider = Divider
# kind=aria note="A checklist line's box in the notes; $line is the line's words, $checked yes when it is ticked"
applications-notes-check = { $checked ->
    [yes] Done: { $line }
   *[no] To do: { $line }
}
# kind=sentence note="The / menu when what was typed after the / names no block"
applications-notes-block-none = No block by that name.
# kind=aria note="The button at the top right of the notes card that opens a guide to what the notes page can do"
applications-notes-help = Formatting help
# kind=heading note="The title of the guide to formatting the notes"
applications-notes-help-title = Formatting
# kind=label note="In the formatting guide: the marks that, typed at the start of a line, make it a heading, a list, a quote or a divider"
applications-notes-help-lines = Start a line with
# kind=label note="In the formatting guide: the keys that style the selected words"
applications-notes-help-words = Style words
# kind=label note="A word style in the notes: heavier type"
applications-notes-style-bold = Bold
# kind=label note="A word style in the notes: slanted type"
applications-notes-style-italic = Italic
# kind=label note="A word style in the notes: a line through the words"
applications-notes-style-strike = Strikethrough
# kind=label note="A word style in the notes: code, in a fixed-width type"
applications-notes-style-code = Code
# kind=sentence note="In the formatting guide, under the marks: / opens the menu of blocks"
applications-notes-help-slash = Or type / and pick a block by name.
# kind=sentence note="In the formatting guide: how a link is made and opened; $link is the keys that open the link field, ⌘ K on a Mac; $key is the key held, ⌘ on a Mac and Ctrl elsewhere"
applications-notes-help-links = Select words and press { $link }, or paste a link over them, to link them. Hold { $key } and click a link to open it.
# kind=label note="The key a shortcut is held with, on keyboards other than a Mac's"
applications-notes-key-ctrl = Ctrl
# kind=label note="The shift key, as printed on keyboards other than a Mac's"
applications-notes-key-shift = Shift
# kind=sentence note="In the formatting guide, under the word styles: selecting words shows a bar of styles over them"
applications-notes-help-select = Or select words and pick a style from the bar over them.
# kind=aria note="The bar of styles that shows over words selected in the notes"
applications-notes-bar = Style the selection
# kind=label note="Names the menu, opened from the selection bar, that changes the selected lines into a heading, a list, a checklist or a quote"
applications-notes-turn-into = Turn into
# kind=aria note="The first button of the selection bar, which shows the kind of line the selection is on and opens Turn into; $block is that kind, such as Heading 1"
applications-notes-turn-into-label = Turn into, now { $block }
# kind=tooltip note="On a style button of the selection bar: the style and its keys; $name is the style, $keys the keys, such as ⌘ B"
applications-notes-style-tip = { $name } ({ $keys })
# kind=button note="In the selection bar: links the selected words to a web or mail address"
applications-notes-link = Link
# kind=aria note="The field in the selection bar where the address of a link is typed"
applications-notes-link-field = Link address
# kind=label note="Shown in the empty link field of the selection bar"
applications-notes-link-placeholder = Paste a link
# kind=button note="In the link field of the selection bar: takes the link off the selected words, keeping the words"
applications-notes-link-remove = Remove link
# kind=error next=none note="Under the link field when what was typed is not a web or mail address; the message is itself the way out, and the field keeps what was typed"
applications-notes-link-invalid = Use a web or email address.
# kind=label same-as=applications-card-ask-outcome note="Opens the three outcomes of a past round"
applications-ws-ask-outcome = How did it go?
# kind=aria note="The eye beside a block's caption: takes the block off this stage's Workspace. $section is the block's name"
applications-ws-hide = Hide { $section }
# kind=aria same-as=applications-menu-label note="The grip beside a block: dragged, it moves the block; pressed, it opens Move up and Move down. $section is the block's name"
applications-ws-move = Move { $section }
# kind=label
applications-ws-move-up = Move up
# kind=label
applications-ws-move-down = Move down
# kind=toast note="The toast after a block is hidden, beside Undo. $section is the block's name"
applications-ws-hidden = { $section } hidden
# kind=error note="A toast when moving, hiding or showing a Workspace block was not saved; the Workspace keeps the change until the page is reloaded"
applications-ws-layout-failed = Couldn't save the Workspace layout. Try again.
# kind=aria note="The plus under the last block: offers the hidden blocks"
applications-ws-add = Add a section
# kind=tooltip note="What the Interviews block holds, under its name in the add menu"
applications-ws-about-interviews = Rounds, their days and how each went
# kind=tooltip note="What the Next step block holds, under its name in the add menu"
applications-ws-about-next = What you do next, and by when
# kind=tooltip note="What the Notes block holds, under its name in the add menu"
applications-ws-about-notes = What you know and who you met
# kind=tooltip note="What the Outcome block holds, under its name in the add menu"
applications-ws-about-outcome = How the application ended
# kind=tooltip note="What the Activity block holds, under its name in the add menu"
applications-ws-about-activity = Comments and what changed

# kind=heading
applications-feed-title = Activity
# kind=empty
applications-feed-empty = No comments or changes yet.
# kind=heading note="In the Activity block when its comments and changes could not be read; Try again follows"
applications-feed-load-failed = Couldn't load the activity
# kind=button note="A folded run of recorded changes, by how many it holds; opened, each change reads on its own line"
applications-feed-fold = { $count ->
        [one] 1 update
       *[other] { $count } updates
    }
# kind=label
applications-comment-placeholder = Write what happened
# kind=button
applications-comment-submit = Comment

## The Tailor your CV step, and the CV kept with a role, under Pipeline in the side column
# kind=label note="The words of the next step a role gets the first time it reaches Researching or Networking; pressed, it hands the role to the person's assistant to tailor their CV"
applications-step-tailor-cv = Tailor your CV
# kind=label note="The same next step while a CV the person's assistant made waits for them; pressed, it opens the CV"
applications-step-review-cv = Review your CV
# kind=heading note="The side column's section under Pipeline holding the CV and cover letter kept with the role, and those sent"
applications-documents-title = CV and cover letter
# kind=label note="Under the CV's page in the section, naming it beside the cover letter's"
applications-cv-name = CV
# kind=label note="Under the cover letter's page in the section, naming it beside the CV's"
applications-letter-name = Cover letter
# kind=aria note="The empty page under the CV heading: opens the computer's file chooser for a CV the person made"
applications-cv-add = Add a CV you made
# kind=label note="On the empty page: a CV file can be dropped on it, or the page pressed to choose one"
applications-cv-empty = Drop your own CV
# kind=label note="On the empty page while a file is held over it"
applications-cv-drop = Drop to add
# kind=aria note="The page drawing of the role's CV: opens it to read"
applications-cv-open = Open the CV
# kind=label note="Under the page of a CV the person's assistant made that they have not chosen yet, and in its reader's head"
applications-cv-draft = CV draft
# kind=status note="On hover over the page of a CV draft: it waits for the person to read and choose it"
applications-cv-draft-waits = Waiting for your review
# kind=aria note="The page drawing of a CV draft: opens it to read"
applications-cv-draft-open = Open the CV draft
# kind=button note="In a CV draft's reader head: the person chooses this CV as the one to send"
applications-cv-use = Use this CV
# kind=sentence note="Asked in the reader before a drafted CV takes the place of one the person chose earlier, whose file is then deleted; $file is that file's name. $since is yes when it was chosen in another window after the person was last asked, so the question is asked again about another file"
applications-cv-use-confirm = { $since ->
        [yes] Your CV for this role is now { $file }. Use this in its place? That one is deleted. A backup may keep a copy.
       *[no] Use this in place of { $file }? That one is deleted. A backup may keep a copy.
    }
# kind=error note="A toast when choosing a drafted CV failed and the API said nothing more"
applications-cv-use-failed = Couldn't use this CV. Try again.
# kind=button note="In a CV draft's reader head: shows what to say to the assistant to have it changed"
applications-cv-ask-changes = Ask for changes
# kind=sentence note="Under the reader's head after Ask for changes: how a changed draft arrives. $adds is no when no assistant app can put the file on the role: the person's settings let none make changes, or none is connected"
applications-cv-changes-say = { $adds ->
        [no] Tell your assistant what to change. It can't add files here, so it gives you the CV to add yourself.
       *[yes] Tell your assistant what to change. The new draft takes this one's place.
    }
# kind=sentence note="Copied and said to the person's assistant; the role's number lets it find the draft through the roleband command, and the person adds what to change"
applications-cv-changes-sentence = Use the roleband command to change my CV draft for role { $id }: “{ $title }” at { $company }.
# kind=label note="A heading on a role's CV tab, over the questions the person's assistant left for them"
applications-cv-turn = Your turn
# kind=button note="On a role's CV tab: opens the way back to the person's assistant, where the CV is made"
applications-cv-back = Back to chat
# kind=sentence note="In the pop-up of Back to chat: how to go on with the CV"
applications-cv-back-say = Go on in the chat you had, or in a new one. Your assistant finds its notes on this role.
# kind=sentence note="Copied and said to the person's assistant; the role's number lets it find its notes and the draft through the roleband command"
applications-cv-back-sentence = Use the roleband command to go on with my CV for role { $id }: “{ $title }” at { $company }.
# kind=label note="A heading on the CV tab: what the posting asks that the CV shows well"
applications-cv-strong = Strong
# kind=label note="A heading on the CV tab: what the posting asks that the CV shows only in part"
applications-cv-thin = Thin
# kind=label note="A heading on the CV tab: what the posting asks that the CV does not show"
applications-cv-missing = Missing
# kind=label note="Beside a line of the CV: the page it is on and the employer or section it stands under, as the CV writes it"
applications-cv-line = page { $page }, { $place }
# kind=label note="Beside a line of the CV that stands under no named section: the page it is on"
applications-cv-line-page = page { $page }
# kind=label note="Under a small page of the CV: its number"
applications-cv-page = { $number }
# kind=label note="Beside the score of a CV, on the CV tab: what the number says. It is never the chance of an interview"
applications-cv-fit = Fit for this role
# kind=aria note="The ring of the score, for a screen reader"
applications-cv-score-said = Fit { $score } of 100
# kind=status note="Under Fit for this role: the score the person's own CV had before this draft was made"
applications-cv-usual-scored = Your usual CV scored { $score }
# kind=label note="Under Fit for this role while there is no draft: the score is that of the CV the person had before"
applications-cv-usual = Your usual CV
# kind=label note="In place of the score of a CV nobody has scored"
applications-cv-no-score = No score yet
# kind=sentence note="Under No score yet, and where the assistant left no notes: how to get them"
applications-cv-ask-notes = Ask in the chat.
# kind=sentence note="On the CV tab when the person's assistant left no notes on the draft; Ask in the chat follows"
applications-cv-no-notes = Your assistant left no notes on this CV.
# kind=sentence note="Over the points of the CV tab once a newer draft took the place of the one they are about"
applications-cv-earlier = These notes are about the draft before this one.
# kind=sentence note="Under the points of the CV tab when the CV is a file whose words could not be read, such as a scan"
applications-cv-not-checked = The lines above could not be checked against this file.
# kind=status note="On the CV tab in place of the pages while the assistant has made no draft"
applications-cv-draft-soon = The draft comes back here
# kind=button note="On the CV tab: opens the CV to read"
applications-cv-read = Read it
# kind=button note="In the CV reader's head: saves the file to the computer"
applications-cv-download = Download
# kind=aria note="The round button on the CV page's corner, shown on hover: saves the file to the computer"
applications-cv-download-label = Download the CV
# kind=status note="On a CV or letter page's mark, on hover, and in its reader's head: the file is the one to send with the next application"
applications-cv-ready = Ready to send
# kind=button note="In a CV or letter reader's head once the role is applied to: the person says the role's drafts went with one application. It names what it records: $held is cv (only a CV draft is held), letter (only a letter) or both (a CV and a letter, which go together)"
applications-documents-mark-sent = { $held ->
        [cv] Mark CV sent
        [letter] Mark letter sent
       *[both] Mark both sent
    }
# kind=button same-as=applications-move-undo note="Takes the place of Mark as sent once it is pressed, while the CV reader stays open: marks the CV not sent again"
applications-cv-mark-sent-undo = Undo
# kind=aria note="The bin in the CV reader's head: asks before deleting the file"
applications-cv-discard-label = Discard the CV
# kind=sentence note="Asked in the CV reader before the file is deleted from the role; its copy in the backups stays"
applications-cv-discard-confirm = Discard this CV? A backup may keep a copy.
# kind=button note="Confirms deleting the CV file"
applications-cv-discard = Discard
# kind=aria note="Closes the CV reader"
applications-cv-close = Close the CV
# kind=sentence note="In the CV reader for a file the browser cannot show, such as a Word document"
applications-cv-no-preview = This kind of file opens in the app it was made in. Download it to read it.
# kind=heading note="In the CV reader when the file could not be read from this computer; Try again follows"
applications-cv-read-failed = Couldn't open the CV
# kind=error note="A toast when the CV page's download corner could not read the file and the API said nothing more"
applications-cv-download-failed = Couldn't download the CV. Try again.
# kind=error note="A toast when a CV the person chose could not be added and the API said nothing more"
applications-cv-add-failed = Couldn't add the CV. Try again.
# kind=error note="A toast when discarding the CV failed and the API said nothing more"
applications-cv-discard-failed = Couldn't discard the CV. Try again.
# kind=error note="A toast when marking the CV sent failed"
applications-cv-sent-failed = Couldn't mark the CV as sent. Try again.
# kind=error note="A toast when Undo after Mark as sent failed: the CV still reads as sent"
applications-cv-unsent-failed = Couldn't undo. Try again.
# kind=aria note="The empty page under the Cover letter label: opens the computer's file chooser for a letter the person wrote"
applications-letter-add = Add a cover letter you wrote
# kind=label note="On the cover letter's empty page: a file can be dropped on it, or the page pressed to choose one"
applications-letter-empty = Drop your letter
# kind=aria note="The page drawing of the role's cover letter: opens it to read"
applications-letter-open = Open the cover letter
# kind=aria note="The round button on the cover letter page's corner, shown on hover: saves the file to the computer"
applications-letter-download-label = Download the cover letter
# kind=aria note="The bin in the cover letter reader's head: asks before deleting the file"
applications-letter-discard-label = Discard the cover letter
# kind=sentence note="Asked in the cover letter reader before the file is deleted from the role; its copy in the backups stays"
applications-letter-discard-confirm = Discard this cover letter? A backup may keep a copy.
# kind=aria note="Closes the cover letter reader"
applications-letter-close = Close the cover letter
# kind=heading note="In the cover letter reader when the file could not be read from this computer; Try again follows"
applications-letter-read-failed = Couldn't open the cover letter
# kind=error note="A toast when the cover letter page's download corner could not read the file and the API said nothing more"
applications-letter-download-failed = Couldn't download the cover letter. Try again.
# kind=error note="A toast when a cover letter the person chose could not be added and the API said nothing more"
applications-letter-add-failed = Couldn't add the cover letter. Try again.
# kind=error note="A toast when discarding the cover letter failed and the API said nothing more"
applications-letter-discard-failed = Couldn't discard the cover letter. Try again.
# kind=button note="In the reader of a CV or letter waiting to be sent: opens the computer's file chooser for a file to put in its place"
applications-document-replace = Replace
# kind=button note="Under the copies sent with the latest application, once the role is applied to: brings back the empty pages, for a CV or letter to send next with a later application"
applications-documents-new-version = New version
# kind=label note="The row under the CV and letter pages when they are the copies sent with the latest application, before its day; also in a sent copy's reader head and on its page's mark"
applications-documents-sent = Sent
# kind=label note="The row under the CV and letter pages when they are drafts made after an application was sent, before that send's day"
applications-documents-last-sent = Last sent
# kind=heading note="Title of the popover the clock beside Sent or Last sent opens: each application sent with the files that went, and the drafts waiting, the newest first"
applications-documents-history-title = Document history
# kind=heading note="A day's name over its records in Application history and Document history. $offset is days before today; $date is the day, with its year when that is not this one"
applications-history-day = { $offset ->
        [0] Today
        [1] Yesterday
       *[other] { $date }
    }
# kind=status note="A line in Document history: an application sent and the files that went with it. $held is cv, letter or both; $cv is applications-cv-name and $letter is applications-documents-history-letter, each a link that opens the file"
applications-documents-history-sent = { $held ->
        [cv] Sent { $cv }
        [letter] Sent { $letter }
       *[both] Sent { $cv } and { $letter }
    }
# kind=label note="The cover letter as named inside a Document history line, a link that opens it. Short, so a line fits one row of the side column with its file names whole"
applications-documents-history-letter = letter
# kind=status note="A line in Document history: a CV or letter kept and not sent yet; $file is applications-cv-name or applications-documents-history-letter, a link that opens it. Short, so the line fits one row with the file name whole"
applications-documents-history-ready = Ready to send: { $file }
# kind=status note="A line in Document history: a CV the person's assistant made that waits for their review; $file is applications-cv-name, a link that opens it"
applications-documents-history-review = To review: { $file }
# kind=button note="In the reader's head of a CV or letter that was sent: turns the reader to the posting as it read on the day of the send. Pressed again, the button there names the CV or the letter and turns back"
applications-posting-then = Posting
# kind=tooltip note="On hover over Posting in a sent CV or letter's reader, and the name of the text it shows, for a screen reader; $day is the day the application was recorded as sent, Nov 18"
applications-posting-then-say = The posting as it read on { $day }
# kind=sentence note="In a sent CV or letter's reader, in the posting's place, for an application sent with no copy of its posting"
applications-posting-then-none = No copy of the posting was kept with this application.
# kind=sentence note="In a sent CV or letter's reader, under the role's title: the posting had no text to keep; $day is the day the application was recorded as sent, Nov 18"
applications-posting-then-no-text = Only the title was known on { $day }.
# kind=heading note="In a sent CV or letter's reader when the kept posting could not be read from this computer; Try again follows"
applications-posting-then-read-failed = Couldn't open the posting
# kind=error note="A toast when marking the CV and letter sent failed"
applications-documents-sent-failed = Couldn't mark them as sent. Try again.

## This week (WeekReview.tsx): the weekly review, read from the same record
## as Insights' funnel. It reports and judges nothing.
# kind=status
applications-week-loading = Loading this week…
# kind=heading
applications-week-load-failed = Couldn't load this week
# kind=heading note="The week's span: the first day to today, each a formatted day"
applications-week-span = { $start } to { $end }
# kind=empty note="Under the week's span, in place of every section, when no role moved, none is waiting and nothing is due in the next seven days"
applications-week-none = Nothing moved and nothing is due.
# kind=heading
applications-week-moved = What moved
# kind=status note="A move between two stages. $from and $to are stage names"
applications-week-move = { $from } to { $to }
# kind=status note="A role that joined the pipeline this week, at the stage $to: Considering when it was saved, a later stage when it was recorded there at once"
applications-week-joined = Saved to { $to }
# kind=status note="Beside a move an assistant made rather than the person"
applications-week-by-assistant = By your assistant
# kind=aria note="The row of counts under the week's span: how many moves went into each stage this week. Each count is a button that filters the week to those moves"
applications-week-entered-label = Moved into, this week
# kind=button note="One count in that row. $stage is a stage name. Pressed, the week shows only the moves into that stage"
applications-week-entered = { $stage } { $count }
# kind=heading note="A group of the Filters menu on This week: the stages the week's moves went into"
applications-week-filter-moved = Moved into
# kind=heading note="A group of the Filters menu on This week: the kinds of work due"
applications-week-filter-due = Due
# kind=label note="A kind of work due, in the Filters menu: next steps whose day has not passed"
applications-week-due-steps = Next steps
# kind=label note="A kind of work due, in the Filters menu: interviews"
applications-week-due-interviews = Interviews
# kind=heading
applications-week-still = What did not move
# kind=status note="How long a role has been at its stage. $stage is a stage name"
applications-week-still-since = { $days ->
    [one] { $stage } for { $days } day
   *[other] { $stage } for { $days } days
}
# kind=heading
applications-week-due = What is due
# kind=status note="A step whose day has passed"
applications-week-due-overdue = Overdue

## Quick capture (QuickCapture.tsx): a next step, a comment or a saved role,
## added from the command palette without leaving the screen
# kind=heading note="The capture dialog's title when it adds a next step"
applications-capture-step-title = Add a next step
# kind=heading note="The capture dialog's title when it adds a comment to a role's activity"
applications-capture-comment-title = Add a comment
# kind=heading note="The capture dialog's title when it saves a role from the Radar to the pipeline"
applications-capture-save-title = Save a role
# kind=status same-as=applications-card-when-detail note="Under a role's title in the capture dialog's list and head: its company, then its stage in the pipeline"
applications-capture-role-meta = { $company } · { $stage }
# kind=button note="Beside the role the capture is for: goes back to the list of roles, keeping what was typed"
applications-capture-change = Change
# kind=label note="In the capture dialog's foot, after the Enter key: Enter chooses the highlighted role"
applications-capture-hint-choose = choose
# kind=status
applications-capture-loading = Loading roles…
# kind=heading note="The role of the posting under the dialog could not be read; Try again is beside it"
applications-capture-role-failed = Couldn't load this role
# kind=label note="Over the search field that finds the role to capture for"
applications-capture-find = Find a role
# kind=empty note="Under the role search while saving a role, before anything is typed"
applications-capture-find-hint = Type a title or a company to find a role on the Radar.
# kind=heading note="The board or the Radar could not be read for the role search; Try again is beside it"
applications-capture-find-failed = Couldn't load the roles
# kind=aria note="The list of roles the search found"
applications-capture-matches = Matching roles
# kind=empty
applications-capture-no-matches = No role matches that.
# kind=empty note="The board search for a step or a comment while nothing is saved or pursued"
applications-capture-board-empty = Nothing in your pipeline yet. Save a role first.
# kind=status note="When the role to save is in the pipeline already: the Save button is off"
applications-capture-saved-already = This role is in your pipeline already.
# kind=label same-as=applications-posting-next-step note="Over the field the next step's words are typed in"
applications-capture-step = Next step
# kind=label note="Over the field the comment is typed in"
applications-capture-comment = Comment
# kind=label same-as=applications-ws-next-due note="Over the next step's optional day"
applications-capture-due = Due
# kind=button same-as=applications-month-today note="A chip for the next step's day: today"
applications-capture-due-today = Today
# kind=button note="A chip for the next step's day: tomorrow"
applications-capture-due-tomorrow = Tomorrow
# kind=button note="A chip for the next step's day: seven days from today"
applications-capture-due-week = Next week
# kind=button note="A chip for the next step's day: opens a month to pick the day from; once a day is picked it shows that day instead"
applications-capture-due-pick = Pick a day
# kind=error note="In the capture dialog when the write or the role search failed; the dialog stays open with what was typed"
applications-capture-failed = Couldn't save it. Try again.
# kind=error note="A toast when a capture failed after its composer had closed for another: its words are gone. $title is the role's title"
applications-capture-failed-on = Couldn't save your words on { $title }. Try again.
# kind=button same-as=applications-interview-cancel
applications-capture-cancel = Cancel
# kind=button
applications-capture-step-add = Add step
# kind=button
applications-capture-comment-add = Add comment
# kind=button
applications-capture-save = Save role
# kind=status note="A toast once the next step was added. $title is the role's title"
applications-capture-step-added = Next step added to { $title }.
# kind=status note="A toast once the comment was added. $title is the role's title"
applications-capture-comment-added = Comment added to { $title }.
# kind=status note="A toast once the role was saved. $title is the role's title"
applications-capture-saved = { $title } saved to your pipeline.
# kind=label same-as=applications-ws-next-add note="First in a Board card's or a List row's menu: opens a field on the role to add a next step"
applications-menu-add-step = Add a next step
# kind=label note="Second in a Board card's or a List row's menu: opens a field on the role to add a comment to its activity"
applications-menu-add-comment = Add a comment
# kind=aria note="The field opened on a Board card or a List row to add a next step. $title is the role's title"
applications-composer-step = Add a next step to { $title }
# kind=aria note="The field opened on a Board card or a List row to add a comment. $title is the role's title"
applications-composer-comment = Add a comment to { $title }
# kind=aria note="The list of changes to the role's interview rounds waiting for the person's answer, over the rounds"
applications-proposals = Proposed changes to the rounds
# kind=status note="A proposed new round: its name as the message or invite gives it, and when (a day and time, or No day yet)"
applications-proposal-add = New round: { $label }, { $when }
# kind=status note="A proposed new date for a round: the round's name and its new day and time"
applications-proposal-date = Move { $label } to { $when }
# kind=status note="A proposal to cancel a round: the round's name"
applications-proposal-cancel = Cancel { $label }
# kind=status note="Where a proposal came from: a recruiter's mail the person's assistant read"
applications-proposal-from-mail = From a recruiter's mail, read by your assistant
# kind=status note="Where a proposal came from: an invite in the person's calendar that names the role's company"
applications-proposal-from-calendar = From an invite in your calendar
# kind=button note="Applies a proposed change to the rounds"
applications-proposal-accept = Accept
# kind=button note="Answers a proposal no; the rounds stay as they are"
applications-proposal-dismiss = Not now
# kind=aria note="$what is the proposal, as its line says it"
applications-proposal-accept-label = Accept: { $what }
# kind=aria note="$what is the proposal, as its line says it"
applications-proposal-dismiss-label = Not now: { $what }
