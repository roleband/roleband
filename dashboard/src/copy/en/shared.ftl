## Words shared by lazy screens, never by the shell: a file the shell imports
## ships every message in it (docs/copy.md section 3).

# kind=status note="A count of roles: 219 roles"
shared-count-role = { $count ->
    [one] { $count } { -role(num: "one") }
   *[other] { $count } { -role(num: "other") }
}
# kind=status note="A count of postings"
shared-count-posting = { $count ->
    [one] { $count } { -posting(num: "one") }
   *[other] { $count } { -posting(num: "other") }
}
# kind=status note="A count of companies"
shared-count-company = { $count ->
    [one] { $count } { -company(num: "one") }
   *[other] { $count } { -company(num: "other") }
}
# kind=label note="The companies a fresh install follows. Used inside sentences"
shared-curated-list = curated list
# kind=button note="The verb for taking a role off the radar, on the eye icon and in menus. Restore puts it back"
shared-hide = Hide
# kind=label note="What a hidden role is: Showing's option for the roles the person hid, whatever their posting's status, and the undo pill's name"
shared-hidden = Hidden
# kind=status note="A results count; $n is the styled number, $count selects the plural" same-as=shared-count-role
shared-results-role = { $count ->
    [one] { $n } { -role(num: "one") }
   *[other] { $n } { -role(num: "other") }
}
# kind=status note="A narrowed count: $n of $t; $total selects the plural"
shared-results-of-role = { $total ->
    [one] { $n } of { $t } { -role(num: "one") }
   *[other] { $n } of { $t } { -role(num: "other") }
}
# kind=status note="The Top picks count; $n is the styled number, $count selects the plural: 4 top picks"
shared-results-pick = { $count ->
    [one] { $n } top pick
   *[other] { $n } top picks
}
# kind=status note="A narrowed Top picks count: $n of $t; $total selects the plural"
shared-results-of-pick = { $total ->
    [one] { $n } of { $t } top pick
   *[other] { $n } of { $t } top picks
}
# kind=status same-as=shared-count-company
shared-results-company = { $count ->
    [one] { $n } { -company(num: "one") }
   *[other] { $n } { -company(num: "other") }
}
# kind=status
shared-results-of-company = { $total ->
    [one] { $n } of { $t } { -company(num: "one") }
   *[other] { $n } of { $t } { -company(num: "other") }
}

## The filter opener (patterns/FilterSurface.tsx), on Radar and Notifications
# kind=button note="Opens the filter panel; also the panel's name"
shared-filters = Filters
# kind=button note="The opener while filters are on: Filters · 2"
shared-filters-count = Filters · { $count }

## A company chip and its hover card (patterns/companies/CompanyChip.tsx)
# kind=aria
shared-company-chip-aria = { $company }, view company profile
# kind=sentence note="A company the user does not follow; the radar shows followed companies only"
shared-company-not-followed = Not on your radar. Follow { $company } to see its roles.
# kind=status
shared-company-open-roles = { $count ->
    [one] { $count } open { -role(num: "one") }
   *[other] { $count } open { -role(num: "other") }
}
# kind=status
shared-company-no-open-roles = No open roles right now
# kind=link note="The hover card's foot; an arrow follows. Not 'Click', which a phone cannot do"
shared-company-view-profile = View profile

## patterns/Pager.tsx
# kind=label note="Names the row of page numbers for screen readers"
shared-pager-label = Pages
# kind=label note="A page number's name for screen readers; the button shows the number alone"
shared-pager-page = Page { $page }

## ui/EChart.tsx
# kind=label wording=as-is
shared-echart-chart-unavailable = Chart unavailable. { $summary }

## ui/FilterRail.tsx
# kind=button
shared-filter-rail-clear = Clear
# kind=button wording=as-is
shared-filter-rail-more = + { $hidden } more
# kind=button wording=as-is
shared-filter-rail-select-all = Select all
# kind=sentence wording=as-is
shared-filter-rail-no-options-match = No options match.
# kind=label wording=as-is
shared-filter-rail-search = Search { $title }
# kind=sentence
shared-filter-rail-search-2 = Search { $title }…
# kind=label wording=as-is
shared-filter-rail-show-all = Show all { $title }
# kind=label wording=as-is
shared-filter-rail-select-all-2 = Select all { $title }

## ui/FilterSelect.tsx
# kind=button wording=as-is same-as=shared-filter-rail-clear
shared-filter-select-clear = Clear
# kind=label wording=as-is
shared-filter-select-filter-by = Filter by { $label }
# kind=aria note="The same button while filters are on; its text shows the count alone: Company · 2"
shared-filter-select-filter-by-count = Filter by { $label }, { $count } selected
# kind=label wording=as-is same-as=shared-filter-rail-search
shared-filter-select-search = Search { $label }
# kind=sentence same-as=shared-filter-rail-search-2
shared-filter-select-search-2 = Search { $label }…

## ui/TimeField.tsx
# kind=button note="Beside a time field: opens a list of times to pick from"
shared-time-field-choose = Choose a time
# kind=label note="The name of the list of times that button opens"
shared-time-field-times = Times

## ui/InfoTip.tsx

## patterns/companies/CompanyChip.tsx
# kind=label wording=as-is
shared-company-chip-summary = { $display_name } summary

## ui/EChart.tsx

## ui/FilterSelect.tsx
# kind=label wording=as-is
shared-filter-select-filter = { $label } filter
# kind=label wording=as-is
shared-filter-select-options = { $label } options

## Fit bands by key (backend/tracker/search/fit.py FIT_BAND_EDGES): the AI screen's
## instrument and the notification digest say the same words.
# kind=label wording=as-is
shared-fit-band-strong = Strong
# kind=label wording=as-is
shared-fit-band-good = Good
# kind=label wording=as-is
shared-fit-band-some = Fair
# kind=label wording=as-is
shared-fit-band-weak = Weak

## Pay a posting shows when only its base is estimated
# kind=label note="A base-pay estimate where no total is known; range is a money range"
shared-pay-est-base = Est. base { $range }
# kind=tooltip
shared-pay-est-base-hint = Base salary only. Bonus and equity aren't known yet.
# kind=tooltip note="The full words behind a TC column or row label, for its hover and screen-reader name"
shared-tc-full = Total compensation
# kind=tooltip note="The full words behind an Est. TC column or row label, for its hover and screen-reader name"
shared-est-tc-full = Estimated total compensation
## The Base column of a role list: one figure, its source in the hover
# kind=tooltip note="The full words behind a Base column label, for its hover and screen-reader name"
shared-base-salary-full = Base salary
# kind=tooltip note="Where a row's base salary comes from: the range the posting states. low and high are money, unit is empty for yearly pay or a unit such as / hr"
shared-base-posted-hint = Posted range: { $low } to { $high }{ $unit }
# kind=tooltip note="Where a row's base salary comes from: the one figure the posting states. amount is money, unit is empty for yearly pay or a unit such as / hr"
shared-base-posted-point-hint = Posted base salary: { $amount }{ $unit }
# kind=tooltip note="Where a row's base salary comes from when the posting states none"
shared-base-estimate-hint = Estimated from the level
# kind=aria note="Read out for a row's empty Base cell"
shared-base-unknown = Base salary not known
# kind=status note="A posting's pay while a plugin answers pay app-wide and has not read its company yet; plugin = the plugin's name"
shared-pay-not-covered = Not read by { $plugin } yet
# kind=tooltip note="Why a posting shows no pay while a plugin answers pay"
shared-pay-not-covered-hint = No estimate until { $plugin } reads this company. Built-in estimates are off while it provides pay.
# kind=link note="Opens Tiingo's page that shows a free price key after sign-up, in a new tab: on the profile's empty price chart and the Stock prices card"
shared-price-feed-get-key = Get a free key

## ui/AsyncBoundary.tsx: what it says when a caller names no whole message of its own
# kind=heading note="An empty state's title"
shared-empty = Nothing here yet
# kind=sentence note="Above the data a failed background refresh left on screen"
shared-refresh-failed = Couldn't update this. Showing the last result.

## The Onboarding pattern (patterns/onboarding/)
# kind=aria note="The steps of an onboarding screen"
shared-onboard-steps = Steps

## ui/CopyField.tsx
# kind=aria note="A field whose text is copied when pressed; $text is the text"
shared-copy-text = Copy “{ $text }”
# kind=status note="For two seconds after the text was copied"
shared-copied = Copied
# kind=error next=none note="The browser refused the clipboard; the text is selected for the person instead. The message is itself the instruction"
shared-copy-failed = Couldn't copy. Copy the selected text yourself.

## Handing work to the person's assistant (patterns/assistantInvite/HandOff.tsx)
# kind=link note="Opens the person's assistant app with the sentence below typed in, for them to send; $app is the app's name, Claude Code or Codex"
shared-hand-off-open = Open in { $app }
# kind=sentence note="Between the button that opens the assistant and the sentence to copy"
shared-hand-off-copy = Or copy this for another assistant.
# kind=sentence note="Over the sentence to copy when RoleBand cannot tell which assistant the person uses"
shared-hand-off-say = Say this to your assistant.
