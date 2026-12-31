## notifications: moved as it was found (wording=as-is)

## features/notifications/DigestPanel.tsx
# kind=sentence
notifications-digest-panel-more-roles-opened-today = { $count ->
    [one] { $hidden } more new role.
   *[other] { $hidden } more new roles.
}
# kind=sentence
notifications-digest-panel-unranked-set-an-intent-statement = { $choice ->
    [yes] Best fit first, from your aim and saved roles.
   *[no] Not ranked yet. Add your aim or save a few roles.
}

## features/notifications/NotificationFilters.tsx
# kind=heading wording=as-is
notifications-notification-filters-status = Status
# kind=label wording=as-is
notifications-notification-filters-read-status = Read status
# kind=label wording=as-is
notifications-notification-filters-all = All
# kind=label wording=as-is
notifications-notification-filters-unread = Unread
# kind=heading wording=as-is
notifications-notification-filters-priority = Priority
# kind=label wording=as-is
notifications-notification-filters-priority-2 = Priority
# kind=label wording=as-is
notifications-notification-filters-high = High
# kind=heading wording=as-is
notifications-notification-filters-scans = Scans
# kind=aria wording=as-is
notifications-notification-filters-filter-by-scan-event = Filter by scan event
# kind=heading wording=as-is
notifications-notification-filters-roles = Roles
# kind=aria wording=as-is
notifications-notification-filters-filter-by-role-event = Filter by role event

## features/notifications/NotificationRow.tsx
# kind=label wording=as-is
notifications-notification-row-unread = unread
# kind=label wording=as-is
notifications-notification-row-show-details = { $choice ->
    [yes] Hide details
   *[no] Show details
}
# kind=aria wording=as-is
notifications-notification-row-copy-notification-text = Copy notification text
# kind=label wording=as-is
notifications-notification-row-copy-notification-text-2 = { $choice ->
    [yes] Your browser blocked clipboard access
   *[no] Copy notification text
}
# kind=label wording=as-is
notifications-notification-row-mark-read = { $choice ->
    [yes] Mark unread
   *[no] Mark read
}
# kind=aria wording=as-is
notifications-notification-row-dismiss = Dismiss
# kind=heading wording=as-is
notifications-notification-row-dismiss-2 = Dismiss
# kind=label wording=as-is
notifications-notification-row-details-for = Details for { $title }
# kind=label wording=as-is
notifications-notification-row-copy-summary = Copy summary
# kind=label wording=as-is
notifications-notification-row-copy-full-details = Copy full details

## features/notifications/NotificationScreen.tsx
# kind=button wording=as-is
notifications-notification-screen-reset-all = Reset all
# kind=label wording=as-is
notifications-notification-screen-nothing-unread = Nothing unread
# kind=button wording=as-is
notifications-notification-screen-mark-all-read = Mark all read
# kind=label wording=as-is
notifications-notification-screen-nothing-here-yet = { $choice ->
    [yes] Nothing matches
   *[no] Nothing here yet
}
# kind=sentence
notifications-notification-screen-scans-new-roles-for-you = { $choice ->
    [yes] No notification matches these filters.
   *[no] Scans, new roles for you and news about roles you saved appear here.
}
# kind=label wording=as-is
notifications-notification-screen-search-notifications = Search notifications
# kind=label wording=as-is
notifications-notification-screen-find-a-role-company-or = Find a role, company or scan…
# kind=tooltip
notifications-notification-screen-clear-every-filter-and-lens = Clear every filter
# kind=status
notifications-notification-screen-loading = Loading notifications…
# kind=heading
notifications-notification-screen-load-failed = Couldn't load notifications
# kind=sentence
notifications-notification-screen-refresh-failed = Couldn't update notifications. Showing the last result.

## features/notifications/diagnostics/NotifDiagnostics.tsx
# kind=sentence
notifications-notif-diagnostics-companies-read = { $total ->
    [one] Scanned { $read } of { $total } company.
   *[other] Scanned { $read } of { $total } companies.
}
# kind=status note="Why one company was not scanned in full, beside its name."
notifications-notif-diagnostics-reason = { $reason ->
    [timeout] Didn't answer in time
    [refused] Refused the scan
    [not_found] Careers page wasn't found
    [elsewhere] Careers page links outside its own site
    [server_error] Careers page answered with an error
    [unreachable] Careers page isn't loading
    [partial] Some roles couldn't be read
   *[unreadable] Careers page couldn't be read
}
# kind=label wording=as-is
notifications-notif-diagnostics-drift-recorded = drift recorded
# kind=label wording=as-is
notifications-notif-diagnostics-unknown-error = unknown error
# kind=toast wording=as-is
notifications-notif-diagnostics-run-started-took = Run #{ $value } ({ $value2 }) · started { $value3 } · took { $duration_seconds }
# kind=label wording=as-is
notifications-notif-diagnostics-copy-blocked = { $choice ->
    [yes] Copied
   *[no] Copy blocked
}
# kind=label wording=as-is
notifications-notif-diagnostics-your-browser-blocked-clipboard-access = Your browser blocked clipboard access
# kind=label wording=as-is
notifications-notif-diagnostics-text = { $choice ->
    [v1] Copied to clipboard
    [v2] Clipboard blocked by browser
   *[v3] { "" }
}

## features/notifications/moved-page/MovedPagePanel.tsx
# kind=button wording=as-is
notifications-moved-page-panel-stop-following = Stop following
# kind=button wording=as-is
notifications-moved-page-panel-find-new-careers-page = Find new careers page
# kind=status
notifications-moved-page-panel-looking-for-s-new-careers = Looking for the new careers page of { $display }…
# kind=button wording=as-is
notifications-moved-page-panel-not-this-one = Not this one
# kind=label wording=as-is
notifications-moved-page-panel-careers-page-link = Careers page link
# kind=button wording=as-is
notifications-moved-page-panel-check = Check
# kind=sentence
notifications-moved-page-panel-roleband-couldn-t-find-it = { $choice ->
    [yes] That link isn't a careers page that can be read.
   *[no] Couldn't find it. Paste the link to the new careers page of { $display }.
}
# kind=sentence
notifications-moved-page-panel-couldn-t-look-just-now = Search failed. Try again, or paste the link to its new careers page.
# kind=label
notifications-moved-page-panel-s-careers-page = Careers page: { $display }
# kind=label wording=as-is
notifications-moved-page-panel-use-this-careers-page = { $choice ->
    [yes] Switching…
   *[no] Use this careers page
}
# kind=sentence
notifications-moved-page-panel-paste-the-link-to-s = Paste the link to the new careers page of { $display }.

## features/notifications/moved-page/model.ts
# kind=label wording=as-is
notifications-model-roles = { $count ->
    [one] { $count2 } role
   *[other] { $count2 } roles
}
# kind=sentence
notifications-model-that-page-lists = { $choice ->
    [yes] That page loads.
   *[no] That page lists { $roles }.
}
# kind=sentence
notifications-model-s-own-careers-page-links = { $choice ->
    [yes] { $display } links to it from its own careers page.
   *[no] { $display2 } links to it from its own careers page: { $roles }.
}
# kind=sentence note="The careers page found is another company's ($owner), and using it would read that company's roles as this one's ($display). Follows one of the other found sentences."
notifications-model-page-of-another-company = It's the careers page of { $owner }, so all of its roles would show under { $display }.
# kind=sentence
notifications-model-found-it-roleband-saw-at = Found it: { $shared } seen at { $display } before.
# kind=label
notifications-model-of-them-roles = { $count ->
    [one] 1 of them
   *[other] { $shared } of them
}
# kind=sentence
notifications-model-found-it-roleband-saw-at-2 = Found it: { $roles }, { $seen } seen at { $display } before.

## features/notifications/sync-progress/SyncContribution.tsx
# kind=label
notifications-sync-contribution-what-has-landed = Finished companies
# kind=label same-as=notifications-model-roles
notifications-sync-contribution-opportunities = { $count ->
    [one] { $total } role
   *[other] { $total } roles
}
# kind=label
notifications-sync-contribution-landed = finished
# kind=label
notifications-sync-contribution-scraping = scanning
# kind=button
notifications-sync-contribution-queued = waiting
# kind=label wording=as-is
notifications-sync-contribution-failed = failed
# kind=label wording=as-is
notifications-sync-contribution-blocked = blocked
# kind=label wording=as-is
notifications-sync-contribution-failed-2 = Failed: { $failed }
# kind=status
notifications-sync-contribution-blocked-the-source-is-refusing = Blocked by their careers page: { $blocked }
# kind=status
notifications-sync-contribution-paused-while-this-computer = Paused while your computer slept or was offline: { $suspended }
# kind=label
notifications-sync-contribution-partial = Partly scanned: { $degraded }
# kind=status
notifications-sync-contribution-scanned-nothing-in-scope = Scanned, no roles for you: { $emptyButFine }
# kind=label wording=as-is
notifications-sync-contribution-more = +{ $length } more
# kind=label
notifications-sync-contribution-opportunities-2 = { $label } · { $count ->
    [one] { $value } role
   *[other] { $value } roles
}
# kind=aria
notifications-sync-contribution-roles-found-per-company = Roles per finished company
# kind=aria
notifications-sync-contribution-opportunities-3 = { $label }: { $value ->
    [one] { $value } role
   *[other] { $value } roles
}
# kind=label wording=as-is
notifications-sync-contribution-more-2 = { $join } +{ $value } more

## features/notifications/sync-progress/SyncProgressPanel.tsx
# kind=sentence
notifications-sync-progress-panel-sources-failed-see-the-run = { $count ->
    [one] { $companiesFailed } company failed. See the scan summary when this finishes.
   *[other] { $companiesFailed } companies failed. See the scan summary when this finishes.
}
# kind=sentence
notifications-sync-progress-panel-nothing-is-written-to-the = Roles reach your radar as each company is scanned.
# kind=label wording=as-is
notifications-sync-progress-panel-scan-progress = Scan progress: { $pHASE_LABEL }
# kind=label wording=as-is
notifications-sync-progress-panel-companies-scanned = Companies scanned
# kind=label
notifications-sync-progress-panel-still-scraping = Still scanning
# kind=label wording=as-is
notifications-sync-progress-panel-roles-found = Roles found
# kind=label
notifications-sync-progress-panel-recorded = From finished companies

## features/notifications/sync-progress/SyncStream.tsx
# kind=label
notifications-sync-stream-scraping-now = Scanning now
# kind=label same-as=notifications-sync-progress-panel-still-scraping note="Under the big number in the scan box: roles found at companies whose scan has not ended. Most are already on the radar"
notifications-sync-stream-held = Still scanning
# kind=label note="Floor of the scan box: roles from companies whose scan has ended. The box is narrow: keep it to two words"
notifications-sync-stream-on-disk = { $written } finished
# kind=label same-as=notifications-sync-progress-panel-roles-found note="Caption under the scan box, naming what it holds: every role this scan found"
notifications-sync-stream-in-memory = Roles found
# kind=sentence
notifications-sync-stream-no-update-for-this-run = No update for { $staleMs }. This scan may have stopped.
# kind=label
notifications-sync-stream-every-source-recorded = Scan finished
# kind=label
notifications-sync-stream-writing-collected-sources-to-the = Adding the last roles
# kind=label
notifications-sync-stream-running-post-passes = Finishing up
# kind=status
notifications-sync-stream-waiting-on-the-first-source = { $choice ->
    [yes] Waiting for the first company · { $companiesQueued } waiting
   *[no] Waiting for the first company
}
# kind=sentence
notifications-sync-stream-opportunities-held-in-memory-written = { $choice ->
    [yes] Scanning now: { $join }. { $written ->
        [one] { $written } role from finished companies
       *[other] { $written } roles from finished companies
    }, { $held } from companies still scanning.
   *[no] { $progress }. { $written ->
        [one] { $written } role from finished companies
       *[other] { $written } roles from finished companies
    }, { $held } from companies still scanning.
}
# kind=label wording=as-is
notifications-sync-stream-path = path("{ $path }")

## features/notifications/sync-progress/model.ts
# kind=label wording=as-is
notifications-model-scanning-companies = Scanning companies
# kind=label same-as=notifications-sync-stream-writing-collected-sources-to-the note="The short step after scanning that finishes the companies the live scan did not"
notifications-model-recording-roles = Adding the last roles
# kind=label wording=as-is same-as=notifications-sync-stream-running-post-passes
notifications-model-finishing-up = Finishing up
# kind=label
notifications-model-sources = { $companiesCollected }/{ $companiesTotal } companies
# kind=status
notifications-model-scanned-found = { $companies } scanned · { $opportunitiesDetected ->
    [one] { $opportunitiesDetected } role found
   *[other] { $opportunitiesDetected } roles found
}

## features/notifications/useNotificationsController.ts
# kind=toast note="$what is a lower-case action phrase from the code: mark that notification read, dismiss that notification, use that careers page, stop following a company. $reason is the failure's own error, or Try again. when the error explains nothing."
notifications-use-notifications-controller-could-not = Couldn't { $what }. { $reason }
# kind=label
notifications-use-notifications-controller-mark-it-read = mark that notification read
# kind=label
notifications-use-notifications-controller-mark-it-unread = { $choice ->
    [yes] mark that notification read
   *[no] mark that notification unread
}
# kind=label wording=as-is
notifications-use-notifications-controller-dismiss-that-notification = dismiss that notification
# kind=label wording=as-is
notifications-use-notifications-controller-removed-from-your-notifications = “{ $title }” removed from your notifications
# kind=label wording=as-is
notifications-use-notifications-controller-undo = Undo
# kind=label wording=as-is
notifications-use-notifications-controller-undo-that = undo that
# kind=label wording=as-is
notifications-use-notifications-controller-use-that-careers-page = use that careers page
# kind=status
notifications-use-notifications-controller-roleband-now-reads-s-new = Now scanning the new careers page of { $display }
# kind=label wording=as-is
notifications-use-notifications-controller-stop-following = stop following { $display }
# kind=label wording=as-is
notifications-use-notifications-controller-stopped-following = Stopped following { $display }
# kind=label wording=as-is
notifications-use-notifications-controller-mark-them-read = mark them read
# kind=label wording=as-is
notifications-use-notifications-controller-marked-notifications-read = { $count ->
    [one] Marked { $updated } notification read
   *[other] Marked { $updated } notifications read
}

## features/notifications/filters.ts (by hand)
# kind=label wording=as-is
notifications-category-scanning = Scanning
# kind=label wording=as-is
notifications-category-scan-problems = Scan problems
# kind=label wording=as-is
notifications-category-ran-out-of-time = Ran out of time
# kind=label wording=as-is
notifications-category-scan-failed = Scan failed
# kind=label wording=as-is
notifications-category-coverage = Coverage
# kind=label wording=as-is
notifications-category-for-you = For you
# kind=label wording=as-is
notifications-category-reminders = Reminders
# kind=label wording=as-is
notifications-category-saved = Saved
# kind=label
notifications-category-pay-up = Posted range up
# kind=label
notifications-category-pay-down = Posted range down
# kind=label wording=as-is
notifications-category-reposted = Reposted
# kind=label wording=as-is
notifications-category-long-open = Long-open
# kind=label wording=as-is
notifications-category-changed = Changed
# kind=label wording=as-is
notifications-category-closed = Closed
# kind=label note="The filter for notifications about roles the person's assistant picked"
notifications-category-top-picks = Top picks
# kind=label note="The filter for notifications that the Top picks checks fell behind"
notifications-category-picks-checks = Top picks checks
# kind=label note="The filter for notifications that a step after the scans has kept failing for days"
notifications-category-steps-failing = Stopped updating

## features/notifications/diagnostics/NotifDiagnostics.tsx

## features/notifications/sync-progress/SyncProgressPanel.tsx
# kind=label wording=as-is
notifications-sync-progress-panel-of = of { $companiesTotal }
# kind=label
notifications-sync-progress-panel-pending = { $opportunitiesPending } still scanning

## Server notifications: the keys the backend writes in `meta.say` (backend/tracker/notifications/say.py),
## frozen with their parameters in backend/tests/fixtures/notification_keys.json. A rewording keeps
## the key. `notificationText.ts` says them. Moved from the Python as it was found: the samples contract
## (`notificationText.test.ts`) proves each renders the server's stored English byte for byte. A sentence
## Python composed from pieces cannot be proven against the as-found snapshot, so it carries no
## wording=as-is and passes the full rules instead.

# kind=notification wording=as-is
notif-companies = { $count ->
    [one] { $count } company
   *[other] { $count } companies
}
# kind=notification wording=as-is
notif-duration-unknown = unknown duration
# kind=notification wording=as-is
notif-duration-seconds = { $s }s
# kind=notification wording=as-is
notif-duration-minutes = { $m }m { $s }s
# kind=notification wording=as-is
notif-duration-hours = { $h }h { $m }m
# kind=notification
notif-sources-all = every company you follow
# kind=notification
notif-sources-more = { $names } and { $more } more
# kind=notification
notif-affected-none = no single company
# kind=notification wording=as-is
notif-closed = { $company } closed a role you saved
# kind=notification
notif-reposted = { $company } reposted a role you saved
# kind=notification
notif-listed-again = { $company } added another posting for a role you saved
# kind=notification wording=as-is
notif-listed = { $company } listed a role you saved
# kind=notification
notif-saved-elsewhere = { $places ->
    [one] { $company } still lists a role you saved in another place
   *[other] { $company } still lists a role you saved in { $places } other places
}
# kind=notification
notif-saved-still-listed = { $company } still lists a role you saved
# kind=notification wording=as-is
notif-saved-elsewhere-body = { $more ->
    [yes] { $title }. The posting you saved closed; the role is still listed in { $places } and more.
   *[no] { $title }. The posting you saved closed; the role is still listed in { $places }.
}
# kind=notification
notif-pay-raised = { $company } raised the posted range on a role you saved
# kind=notification
notif-pay-lowered = { $company } lowered the posted range on a role you saved
# kind=notification
notif-pay-change = { $title }: { $before } → { $after }
# kind=notification
notif-updated-long-open = { $company } updated a long-open role you saved
# kind=notification wording=as-is
notif-changed = { $company } changed a role you saved
# kind=notification
notif-digest = { $count ->
    [one] { $count } new role on your radar today
   *[other] { $count } new roles on your radar today
}
# kind=notification wording=as-is
notif-digest-lead = { $title } at { $company }
# kind=notification wording=as-is
notif-digest-fit = { $band } fit: { $lead }
# kind=notification
notif-digest-more = { $lead }, plus { $more } more
# kind=notification wording=as-is
notif-follow-up = Follow up with { $company } · { $when }
# kind=notification wording=as-is
notif-due-today = due today
# kind=notification wording=as-is
notif-overdue = { $days }d overdue
# kind=notification
notif-follow-up-body = { $action }: { $title } ({ $stage })
# kind=notification
notif-no-next-action = No next step set
# kind=notification note="An offer's deadline in the bell; $when is one of the next three"
notif-offer-expires = Offer from { $company } · { $when }
# kind=notification
notif-offer-expires-soon = expires within a day
# kind=notification
notif-offer-expires-in = { $days ->
    [one] expires in { $days } day
   *[other] expires in { $days } days
}
# kind=notification
notif-offer-expired = expired
# kind=notification
notif-offer-expires-body = { $title }: accept, negotiate or ask for more time
# kind=notification note="The body of an offer whose deadline has passed: it cannot be accepted as it stands"
notif-offer-expired-body = { $title }: ask whether the offer still stands
# kind=notification
notif-gone-quiet = No news from { $company } in { $days } days
# kind=notification
notif-gone-quiet-body = { $title } ({ $stage }): time to follow up, or set a next step
# kind=notification
notif-coverage-unreachable = Its careers page isn't loading.
# kind=notification
notif-coverage-unreadable = Its careers page loads, but nothing on it can be read.
# kind=notification
notif-coverage-partial = Scans reach only part of its careers page.
# kind=notification wording=as-is
notif-coverage-unknown = No scan has reached its careers page.
# kind=notification
notif-coverage-waiting-title = Waiting to scan { $company }
# kind=notification
notif-coverage-waiting-outage = Waiting to scan { $count } companies
# kind=notification
notif-coverage-empty-listing = Its careers page loads with no roles on it.
# kind=notification
notif-coverage-board-missing = Its careers page is no longer at its last address.
# kind=notification wording=as-is
notif-coverage-scan-title = { $days ->
    [0] Couldn't scan { $company }
    [one] Couldn't scan { $company } · { $days } day
   *[other] Couldn't scan { $company } · { $days } days
}
# kind=notification
notif-coverage-not-scanned-since = It hasn't had a full scan since { $day }, so new roles from { $company } may be missing. This clears on its next full scan.
# kind=notification
notif-coverage-not-scanned = It hasn't had a full scan yet, so new roles from { $company } may be missing. This clears on its next full scan.
# kind=notification wording=as-is
notif-coverage-empty-title = { $days ->
    [0] { $company } lists no roles
    [one] { $company } lists no roles · { $days } day
   *[other] { $company } lists no roles · { $days } days
}
# kind=notification wording=as-is
notif-coverage-empty-moved = If { $company } is still hiring, its roles may have moved to a new careers page.
# kind=notification
notif-coverage-held-until-listed = { $held ->
    [one] { $held } role stays as last seen until it lists roles again.
   *[other] { $held } roles stay as last seen until it lists roles again.
}
# kind=notification
notif-coverage-gone-title = { $days ->
    [0] Careers page gone: { $company }
    [one] Careers page gone: { $company } · { $days } day
   *[other] Careers page gone: { $company } · { $days } days
}
# kind=notification wording=as-is
notif-coverage-gone-moved = { $company } has likely moved its roles to a new careers page. Find its new careers page, or stop following { $company }.
# kind=notification
notif-coverage-held-until-then = { $held ->
    [one] { $held } role stays as last seen until then.
   *[other] { $held } roles stay as last seen until then.
}
# kind=notification wording=as-is
notif-coverage-outage = { $days ->
    [0] Couldn't scan { $count } companies
    [one] Couldn't scan { $count } companies · { $days } day
   *[other] Couldn't scan { $count } companies · { $days } days
}
# kind=notification
notif-coverage-outage-since = None of them has had a full scan since { $day }, so new roles may be missing. This clears as scans get through.
# kind=notification wording=as-is
notif-coverage-outage-body = None of them has had a full scan, so new roles may be missing. This clears as scans get through.
# kind=notification wording=as-is
notif-scan-started = Scan started
# kind=notification
notif-scan-started-body = Scanning { $count ->
    [one] { $count } company
   *[other] { $count } companies
}: { $sources }.
# kind=notification
notif-scan-started-all-body = Scanning { $sources }.
# kind=notification
notif-scan-summary = Roles: { $found } found · { $created } added · { $updated } seen again or closed
# kind=notification
notif-scan-summary-skipped = Roles: { $found } found · { $created } added · { $updated } seen again or closed · { $skipped } skipped or unchanged
# kind=notification wording=as-is
notif-finished-at = Finished at { $at } after { $duration }.
# kind=notification wording=as-is
notif-failed-at = Failed at { $at } after { $duration }.
# kind=notification wording=as-is
notif-scan-stopped = Scan stopped
# kind=notification
notif-stopped-before-any = You stopped it before it scanned any company.
# kind=notification
notif-stopped-after = You stopped it after it scanned { $companies }.
# kind=notification wording=as-is
notif-problems-at = Problems at: { $affected }.
# kind=notification
notif-read-saved = What it found is saved.
# kind=notification wording=as-is
notif-scan-failed = Couldn't scan, nothing was updated
# kind=notification
notif-run-failed = scan failed
# kind=notification
notif-scan-derivation-failed = Scan finished, but a step after it didn't
# kind=notification
notif-post-pass-unfinished = A step after the scan didn't finish. The error is in the details.
# kind=notification
notif-every-source-delivered = Every company was scanned, but a step after the scan didn't finish. The error is in the details.
# kind=notification
notif-data-saved = What the scan found is saved.
# kind=notification wording=as-is
notif-scan-problems = Scan finished with problems
# kind=notification note="A list of two to four company names: the first ones comma-joined, then the last."
notif-names-list = { $lead } and { $last }
# kind=notification
notif-scan-not-scanned = Couldn't scan { $companies }
# kind=notification
notif-scan-partly-read = Couldn't fully scan { $companies }
# kind=notification note="The careers site took too long to answer."
notif-reason-timeout = { $count ->
    [one] { $sources } didn't answer in time.
   *[other] { $sources } didn't answer in time.
}
# kind=notification note="The careers site answered with a refusal (forbidden, too many requests, a bot wall)."
notif-reason-refused = { $count ->
    [one] { $sources } refused the scan.
   *[other] { $sources } refused the scan.
}
# kind=notification
notif-reason-not-found = { $count ->
    [one] { $sources }'s careers page wasn't found.
   *[other] The careers pages of { $sources } weren't found.
}
# kind=notification note="The careers page sends the scan to an address outside the company's own careers site, which scans do not follow."
notif-reason-elsewhere = { $count ->
    [one] { $sources }'s careers page links outside its own site.
   *[other] The careers pages of { $sources } link outside their own sites.
}
# kind=notification
notif-reason-server-error = { $count ->
    [one] { $sources }'s careers page answered with an error.
   *[other] The careers pages of { $sources } answered with an error.
}
# kind=notification
notif-reason-unreachable = { $count ->
    [one] { $sources }'s careers page isn't loading.
   *[other] The careers pages of { $sources } aren't loading.
}
# kind=notification
notif-reason-unreadable = { $count ->
    [one] { $sources }'s careers page couldn't be read.
   *[other] The careers pages of { $sources } couldn't be read.
}
# kind=notification note="The scan read the careers page, but not all of it."
notif-reason-partial = Some roles at { $sources } couldn't be read.
# kind=notification
notif-kept-last-seen = { $count ->
    [one] Its roles stay as last seen, and the next scan tries again.
   *[other] Their roles stay as last seen, and the next scan tries again.
}
# kind=notification note="Said instead of notif-kept-last-seen when a company refused the scan outright, which the next scan does not retry at once."
notif-kept-last-seen-held = { $count ->
    [one] Its roles stay as last seen.
   *[other] Their roles stay as last seen.
}
# kind=notification
notif-next-scan-retries = The next scan tries again.
# kind=notification
notif-asleep = Your computer slept for { $duration } during the scan, which can cut a company's scan short.
# kind=notification
notif-unreached = { $count ->
    [one] { $sources } wasn't reached before the scan's time limit. Its postings stay as last seen until the next scan.
   *[other] { $sources } weren't reached before the scan's time limit. Their postings stay as last seen until the next scan.
}
# kind=notification note="Both forms read the same in English; the select on $count stays for languages that need it."
notif-offline = { $count ->
    [one] Couldn't scan { $sources }: no internet connection. The next scan tries again.
   *[other] Couldn't scan { $sources }: no internet connection. The next scan tries again.
}
# kind=notification
notif-cut-short = Stopped at the scan's time limit: { $sources }. What was found is saved, and postings there stay as last seen.
# kind=notification
notif-unfinished-u = Scan ran out of time before { $unreached }
# kind=notification
notif-unfinished-o = Scan lost its internet connection at { $offline }
# kind=notification
notif-unfinished-c = Scan only partly covered { $cut }
# kind=notification
notif-unfinished-uo = Scan ran out of time before { $unreached } and lost its internet connection at { $offline }
# kind=notification
notif-unfinished-uc = Scan ran out of time before { $unreached } and only partly covered { $cut } more
# kind=notification
notif-unfinished-oc = Scan lost its internet connection at { $offline } and only partly covered { $cut } more
# kind=notification
notif-unfinished-uoc = Scan ran out of time before { $unreached }, lost its internet connection at { $offline } and only partly covered { $cut } more
# kind=notification note="The person's assistant picked a role at $company; the role's title follows as the body"
notif-top-pick = New top pick at { $company }
# kind=notification note="A step after the scans has kept failing for days, so what it works out about roles (similar roles, levels, places) is out of date"
notif-steps-failing = Part of your radar has stopped updating
# kind=notification note="After that title: $count is how many steps fail, $day the day the first of them began to"
notif-steps-failing-since = { $count ->
    [one] The step that updates it has kept failing since { $day }.
   *[other] { $count } steps that update it have kept failing, the first since { $day }.
}
# kind=notification
notif-steps-failing-saved = Scans still save the roles they find. The error is in the details.
# kind=notification note="The checks for top picks have not finished in a day and a half while roles wait"
notif-picks-late = Top picks checks are late
# kind=notification note="After the late title: $day is the day a check last finished"
notif-picks-last-check = The last check finished on { $day }.
# kind=notification note="Top picks was turned on, roles have waited a day and a half, and no check has finished"
notif-picks-never-ran = No top picks check has run yet
# kind=notification note="The newest check for top picks ended before it read everything"
notif-picks-stopped = The last top picks check stopped early
# kind=notification note="After a stalled-checks title: $count is how many roles wait for the checks"
notif-picks-waiting = { $count ->
    [one] { $count } role is waiting to be read.
   *[other] { $count } roles are waiting to be read.
}

## A notification's priority code on its badge.
# kind=label wording=as-is
notifications-priority-high = high
# kind=label wording=as-is
notifications-priority-normal = normal
# kind=label wording=as-is
notifications-priority-low = low
