## role: moved as it was found (wording=as-is)

## features/job-detail/JobCompPanel.tsx
# kind=label wording=as-is
role-job-comp-panel-base = Base
# kind=label note="Names the help mark beside the line above"
role-job-comp-panel-about-base-salary = About base salary
# kind=tooltip note="What base salary is, for a reader the line beside it assumes too much of"
role-job-comp-panel-base-salary-is-the-fixed = Base salary is the fixed cash a role pays in a year, before any bonus or equity.
# kind=label wording=as-is
role-job-comp-panel-stated = stated
# kind=label wording=as-is
role-job-comp-panel-estimated = estimated
# kind=sentence
role-job-comp-panel-from-the-posting-s-pay = From the posting's compensation field, not its text.
# kind=label wording=as-is
role-job-comp-panel-bonus = Bonus
# kind=label wording=as-is
role-job-comp-panel-equity = Equity
# kind=label note="What sets base apart from the two beside it: the money that arrives whatever happens. Never a pay cadence, which the posting does not give"
role-job-comp-panel-guaranteed-cash = guaranteed cash
# kind=label wording=as-is
role-job-comp-panel-target-not-guaranteed = target, not guaranteed
# kind=label wording=as-is
role-job-comp-panel-per-year-vests-over-time = per year, vests over time
# kind=label wording=as-is
role-job-comp-panel-measured-split = Measured split
# kind=label wording=as-is
role-job-comp-panel-split-from-another-discipline = Split from another discipline
# kind=label wording=as-is
role-job-comp-panel-estimated-split = Estimated split
# kind=tooltip
role-job-comp-panel-this-company-s-real-base = From this company's own levels
# kind=label wording=as-is
role-job-comp-panel-no-measured-split-for-this = No measured split for this discipline: scaled from this company's numbers for the same level in another discipline
# kind=label
role-job-comp-panel-no-measured-split-for-this-2 = Estimated from the level
# kind=aria
role-job-comp-panel-about-the-split = About this split
# kind=sentence
role-job-comp-panel-posted-band-sits-well-above = The posted range sits well above this company's measured { $band } base salary, so the level may be higher.
# kind=sentence
role-job-comp-panel-posted-band-sits-well-below = The posted range sits well below this company's measured { $band } base salary, so the level may be lower.
# kind=label wording=as-is
role-job-comp-panel-yr = / yr
# kind=label wording=as-is
role-job-comp-panel-mo = / mo
# kind=label wording=as-is
role-job-comp-panel-hr = / hr
# kind=sentence
role-job-comp-panel-the-posting-s-wording-and = It's unclear whether this is per month or per year. See the employer's own words below.
# kind=sentence
role-job-comp-panel-states-this-as-total-annual = { $company } lets each person pick their own mix of base salary and equity, so there's no fixed split.
# kind=label wording=as-is
role-job-comp-panel-total-compensation = total compensation
# kind=label wording=as-is
role-job-comp-panel-basis-not-stated = basis not stated
# kind=sentence
role-job-comp-panel-the-posting-states-this-figure = The posting doesn't say whether this is base salary or total compensation.
# kind=label
role-job-comp-panel-estimated-total-package = { $choice ->
    [yes] Posted total compensation
   *[no] Estimated total compensation
}
# kind=label
role-job-comp-panel-estimated-total-comp = Estimated total compensation
# kind=label wording=as-is
role-job-comp-panel-stated-by-the-employer = Stated by the employer
# kind=label note="Heading over the employer's own yearly base salary figure"
role-job-comp-panel-base-stated-by-the-employer = Stated base salary
# kind=label wording=as-is
role-job-comp-panel-of-base-stated = { $round }% of base, stated

## features/job-detail/JobDescription.tsx
# kind=sentence
role-job-description-no-description-captured = No description for this role.
# kind=status note="Under the Description heading while the text of a role that opened without one is read from the employer's site. $company is the company's name"
role-job-description-reading = Getting the description from { $company }…
# kind=aria note="Names the moving line under role-job-description-reading"
role-job-description-reading-progress = Getting the description
# kind=status note="Replaces role-job-description-reading when the employer's site has not answered after a few seconds; the link role-job-description-open-posting follows it"
role-job-description-reading-slow = { $company }'s site is slow to answer.
# kind=sentence note="Under the Description heading when the read found no description; Try again and the link role-job-description-open-posting follow it"
role-job-description-read-failed = Couldn't get the description from { $company }'s site just now.
# kind=link note="Opens the posting on the employer's own site in a new tab, after role-job-description-reading-slow or role-job-description-read-failed"
role-job-description-open-posting = Read it on { $company }'s site
# kind=status note="Said by screen readers, not shown, when the text read from the employer's site comes in under the Description heading, in place of role-job-description-reading. $company is the company's name"
role-job-description-arrived = Got the description from { $company }'s site.

## features/job-detail/JobDetail.tsx
# kind=button wording=as-is
role-job-detail-back = Back
# kind=label wording=as-is
role-job-detail-1-in-compare-pick-one = 1 in compare · pick one more
# kind=button wording=as-is
role-job-detail-compare-roles = Compare { $compareCount } roles
# kind=link note="Opens the employer's site to apply; shown until the person has applied"
role-job-detail-view-apply = Apply
# kind=heading note="Over the two steps at the end of a posting"
role-job-detail-next-kicker = Next steps
# kind=status note="Beside Next steps and in the Tailor CV popover, while the role is not saved: either step saves it"
role-job-detail-next-saves = Saves the role to your pipeline
# kind=link note="Step 1 at the end of a posting: opens the Tailor CV popover"
role-job-detail-next-tailor-title = Tailor your CV for this role
# kind=sentence note="Under step 1 at the end of a posting"
role-job-detail-next-tailor-meta = Your assistant drafts it from your background and this posting.
# kind=link note="Step 2 at the end of a posting: opens the employer's form in a new tab and saves the role"
role-job-detail-next-apply-title = Apply on { $company }'s site
# kind=heading
role-job-detail-tailor-heading = Tailor your CV for this role
# kind=sentence note="Under the heading of the Tailor CV popover: what comes of it. $adds is no when the person's settings let no assistant app make changes, so it cannot put the file on the role"
role-job-detail-tailor-back = { $adds ->
        [no] Your assistant can't add files here, so it gives you the CV to add yourself.
       *[yes] The draft comes back to this role for you to review.
    }
# kind=sentence note="Copied and said to the person's assistant; the role's number lets it read this posting through the roleband command"
role-job-detail-tailor-sentence = Use the roleband command to tailor my CV for role { $id }: “{ $title }” at { $company }.
# kind=status note="At the foot of the Tailor CV popover, for a role not past Considering: starting the CV moves it. $ways is either when a button that opens the assistant stands over the sentence to copy, copy when there is only the sentence. $stage is taxonomy-stage-researching"
role-job-detail-tailor-moves = { $ways ->
        [copy] Copying it moves the role to { $stage }.
       *[either] The role moves to { $stage } once you open your assistant or copy this.
    }
# kind=link note="Step 1 at the end of a posting while a CV the person's assistant made waits for them: opens it to read"
role-job-detail-next-review-title = Review your CV
# kind=status note="Under step 1 while a drafted CV waits; $when is the day and time it came"
role-job-detail-next-review-meta = Drafted { $when }
# kind=link note="Step 1 at the end of a posting once the person has a CV for the role: opens it to read"
role-job-detail-next-ready-title = Your CV is ready
# kind=sentence note="Shown in place of the sentence when no assistant is set up"
role-job-detail-tailor-connect = Connect Claude Code or Codex first. It reads the posting and your background, and drafts the CV.
# kind=link note="Opens Settings, AI, where an assistant is connected"
role-job-detail-tailor-connect-link = Connect an assistant
# kind=label wording=as-is
role-job-detail-postings = { $lineage_size } postings
# kind=label wording=as-is
role-job-detail-reposted = reposted ×{ $repost_count }
# kind=label wording=as-is
role-job-detail-description = Description
# kind=label wording=as-is
role-job-detail-details = Details
# kind=label wording=as-is
role-job-detail-team = Team
# kind=label wording=as-is
role-job-detail-workplace = Workplace
# kind=label wording=as-is
role-job-detail-status = Status
# kind=label wording=as-is
role-job-detail-to-apply = To apply
# kind=label wording=as-is
role-job-detail-more-like-this = More like this
# kind=label wording=as-is
role-job-detail-other-companies = Other companies
# kind=label wording=as-is
role-job-detail-same-company = Same company · { $company }
# kind=toast
role-job-detail-could-not-unsave-this-role = { $choice ->
    [yes] Couldn't save this role
   *[no] Couldn't remove this role from your pipeline
}
# kind=label wording=as-is
role-job-detail-role = { $choice ->
    [yes] Role: { $title }
   *[no] Role
}
# kind=aria wording=as-is
role-job-detail-back-2 = Back
# kind=aria note="Back, naming the view the posting returns to: Radar, Board, Considering or Up next"
role-job-detail-back-to = Back to { $view }
# kind=aria note="A posting's tabs for a role in the pipeline: the posting, the person's own work on the role, and the CV made for it"
role-job-detail-tabs = Posting and workspace
# kind=label note="The tab that shows the posting itself, beside Workspace"
role-job-detail-tab-posting = Posting
# kind=label
role-job-detail-tab-workspace = Workspace
# kind=label note="The tab that shows the CV made for the role, after Workspace"
role-job-detail-tab-cv = CV
# kind=tooltip
role-job-detail-compare-is-full-max = Compare is full: { $compareCap } at most
# kind=label wording=as-is
role-job-detail-compare = { $choice ->
    [yes] In compare
   *[no] Compare
}
# kind=sentence
role-job-detail-it-s-no-longer-in = This role no longer exists.
# kind=tooltip
role-job-detail-questions-the-employer-added-beyond = Questions the employer asks beyond name, contact details and CV
# kind=tooltip wording=as-is
role-job-detail-similarity = Similarity

## features/job-detail/JobRequirementsPanel.tsx
# kind=sentence
role-job-requirements-panel-no-explicit-skill-requirements-found = No explicit skill requirements found in this posting. That means none matched the known skills, not that the role needs no skills.
# kind=label wording=as-is
role-job-requirements-panel-core-skills = Core skills
# kind=label wording=as-is
role-job-requirements-panel-supporting = Supporting
# kind=button wording=as-is
role-job-requirements-panel-show-more = Show { $value } more
# kind=label wording=as-is
role-job-requirements-panel-industry = Industry
# kind=label wording=as-is
role-job-requirements-panel-qualifications = Qualifications
# kind=label wording=as-is
role-job-requirements-panel-ways-of-working = Ways of working
# kind=label wording=as-is
role-job-requirements-panel-role-requirements = Role requirements
# kind=heading wording=as-is
role-job-requirements-panel-what-this-role-asks-for = What this role asks for
# kind=sentence
role-job-requirements-panel-importance-reflects-how-strongly-this = How strongly the posting stresses each item, in its own words. It says nothing about your chances.
# kind=label wording=as-is
role-job-requirements-panel-required = { $requiredYears } { $requiredYears2 } required
# kind=label wording=as-is
role-job-requirements-panel-core = { $core } core
# kind=label wording=as-is
role-job-requirements-panel-supporting-2 = { $supporting } supporting
# kind=label wording=as-is
role-job-requirements-panel-sources = { $count ->
    [one] { $sources } source
   *[other] { $sources } sources
}
# kind=button wording=as-is
role-job-requirements-panel-show-in-description = Show in description
# kind=label wording=as-is
role-job-requirements-panel-required-2 = Required
# kind=label wording=as-is
role-job-requirements-panel-preferred = Preferred
# kind=label wording=as-is
role-job-requirements-panel-used-in-role = Used in role
# kind=label wording=as-is
role-job-requirements-panel-mentioned = Mentioned
# kind=label wording=as-is
role-job-requirements-panel-technology = Technology
# kind=label wording=as-is
role-job-requirements-panel-skill = Skill
# kind=label wording=as-is
role-job-requirements-panel-language = Language
# kind=label wording=as-is
role-job-requirements-panel-framework = Framework
# kind=label wording=as-is
role-job-requirements-panel-ml-ai = ML / AI
# kind=label wording=as-is
role-job-requirements-panel-cloud = Cloud
# kind=label wording=as-is
role-job-requirements-panel-data = Data
# kind=label wording=as-is
role-job-requirements-panel-infra = Infra
# kind=label wording=as-is
role-job-requirements-panel-security = Security
# kind=label wording=as-is
role-job-requirements-panel-process = Process
# kind=label wording=as-is
role-job-requirements-panel-leadership = Leadership
# kind=label wording=as-is
role-job-requirements-panel-collaboration = Collaboration
# kind=label wording=as-is
role-job-requirements-panel-years = { $count ->
    [one] year
   *[other] years
}
# kind=aria wording=as-is
role-job-requirements-panel-role-requirements-2 = Role requirements
# kind=sentence
role-job-requirements-panel-this-posting-has-no-stored = { $choice ->
    [yes] Analyzing requirements…
   *[no] This posting has no text to analyze.
}
# kind=label wording=as-is
role-job-requirements-panel-preferred-2 = { $choice ->
    [yes] Required
   *[no] Preferred
}
# kind=label
role-job-requirements-panel-show-evidence = { $choice ->
    [yes] Hide quotes
   *[no] Show quotes
}
# kind=aria
role-job-requirements-panel-ways-of-working-evidence = Ways of working quotes
# kind=label wording=as-is
role-job-requirements-panel-about-importance = About importance
# kind=label wording=as-is
role-job-requirements-panel-important = { $choice ->
    [yes] Core
   *[no] Important
}
# kind=sentence
role-job-requirements-panel-skill-sources-show-evidence = { $count ->
    [one] { $display }, { $bandLabel } { $modality } skill, { $sources } source. Show quotes.
   *[other] { $display }, { $bandLabel } { $modality } skill, { $sources } sources. Show quotes.
}
# kind=label wording=as-is
role-job-requirements-panel-requirement-sources = { $count ->
    [one] { $display }: { $bandLabel } requirement, { $modality }, { $sources } source
   *[other] { $display }: { $bandLabel } requirement, { $modality }, { $sources } sources
}
# kind=aria note="How strongly the posting stresses a skill, as $bandLabel inside the two screen-reader sentences above: Python, core required skill"
role-job-requirements-panel-importance-inline = { $band ->
    [core] core
   *[other] important
}
# kind=aria note="How the posting asks for a skill, as $modality inside the two screen-reader sentences above: Python, core required skill"
role-job-requirements-panel-modality-inline = { $modality ->
    [required] required
    [preferred] preferred
    [used_in_role] used in role
   *[context] mentioned
}
# kind=label wording=as-is
role-job-requirements-panel-title = Title

## features/job-detail/LineageDiff.tsx
# kind=label
role-lineage-diff-not-disclosed = not posted
# kind=label wording=as-is
role-lineage-diff-title-changed = Title changed
# kind=label wording=as-is
role-lineage-diff-level-changed = Level changed
# kind=label
role-lineage-diff-pay-band-newly-disclosed = { $choice ->
    [yes] Posted range moved
   *[no] Range newly posted
}
# kind=label
role-lineage-diff-pay-basis-changed = Posted range basis changed
# kind=label wording=as-is
role-lineage-diff-locations-changed = Locations changed
# kind=label wording=as-is
role-lineage-diff-estimate-changed = Estimate changed
# kind=aria wording=as-is
role-lineage-diff-changes-since-the-previous-posting = Changes since the previous posting

## features/job-detail/LineageStack.tsx
# kind=sentence
role-lineage-stack-could-not-load-posting-history = Couldn't load posting history. Try again.
# kind=label wording=as-is
role-lineage-stack-postings-of-this-role = { $size } postings of this role
# kind=label wording=as-is
role-lineage-stack-first-seen = first seen { $relDays }
# kind=label
role-lineage-stack-req = ID { $id }
# kind=label wording=as-is
role-lineage-stack-locations = Locations
# kind=label
role-lineage-stack-comp-est = Est. TC
# kind=label wording=as-is
role-lineage-stack-first-seen-2 = First seen
# kind=label wording=as-is
role-lineage-stack-changes-from-the-previous-posting = Changes from the previous posting
# kind=aria wording=as-is
role-lineage-stack-posting-history = Posting history
# kind=aria wording=as-is
role-lineage-stack-previous-posting = Previous posting
# kind=aria wording=as-is
role-lineage-stack-postings = Postings
# kind=label note="A posting's dot in a role's posting history, for a screen reader; $role is role-lineage-stack-role, left out when the posting has none"
role-lineage-stack-posting = { $choice ->
    [yes] Posting { $seq }: { $role }
   *[no] Posting { $seq }
}
# kind=label note="What one posting of a role posted more than once is: the first, one posted again after an earlier one, or one listed while an earlier one was still open"
role-lineage-stack-role = { $role ->
    [original] original
    [duplicate] another posting
   *[repost] reposted
}
# kind=label note="Badge on the posting shown in a role's posting history: what it is and its place in the order, original · #1"
role-lineage-stack-badge = { $choice ->
    [yes] { $role } · #{ $seq }
   *[no] #{ $seq }
}
# kind=aria wording=as-is
role-lineage-stack-next-posting = Next posting
# kind=label wording=as-is
role-lineage-stack-last-seen = { $choice ->
    [yes] Closed
   *[no] Last seen
}

## features/job-detail/ListingAge.tsx
# kind=label
role-listing-age-reading-the-history = Loading the history…
# kind=status
role-listing-age-couldn-t-read-the-history = Couldn't load the history.
# kind=button
role-listing-age-retry = Try again
# kind=label wording=as-is
role-listing-age-role-listed-for-across-postings = Role listed for { $days } across { $postings } postings.
# kind=button wording=as-is
role-listing-age-compare-the-postings = Compare the postings
# kind=label wording=as-is
role-listing-age-possibly-the-same-role-not = Possibly the same role: { $value }, not counted until confirmed.
# kind=button wording=as-is
role-listing-age-review = Review
# kind=label wording=as-is
role-listing-age-listed-for = Listed for
# kind=label
role-listing-age-listing-history = Posting history
# kind=label wording=as-is
role-listing-age-role = Role
# kind=label wording=as-is
role-listing-age-first-listed-postings = First listed { $roleSince } · { $rolePostings } postings
# kind=tooltip wording=as-is
role-listing-age-title = Title
# kind=label
role-listing-age-stated-pay = Posted range
# kind=label wording=as-is
role-listing-age-level = Level
# kind=label wording=as-is
role-listing-age-discipline = Discipline
# kind=label wording=as-is
role-listing-age-location = Location
# kind=label wording=as-is same-as=role-job-detail-tab-posting
role-listing-age-posting = Posting
# kind=label
role-listing-age-same-role-matched-automatically = { $choice ->
    [yes] same role, confirmed
   *[no] same role, paired automatically
}
# kind=label wording=as-is
role-listing-age-published-by-the-employer = Published by the employer
# kind=label
role-listing-age-the-start = counted from here
# kind=label same-as=role-lineage-stack-first-seen-2
role-listing-age-first-seen-by-roleband = First seen
# kind=label wording=as-is
role-listing-age-gone-from-the-careers-page = Gone from the careers page
# kind=status
role-listing-age-came-back-same-requisition = Came back with the same ID
# kind=label wording=as-is
role-listing-age-employer-changed-its-date-to = Employer changed its date to { $to_at }
# kind=label
role-listing-age-never-the-start = not counted from here
# kind=label wording=as-is
role-listing-age-an-earlier-posting-was-listed = { $choice ->
        [yes] Earlier posting { $posting } listed
       *[no] An earlier posting was listed
    }{ $choice2 ->
        [yes] , closed { $until }
       *[no] { "" }
    }
# kind=label wording=as-is
role-listing-age-reposted = { $choice ->
    [yes] Reposted as { $posting }
   *[no] Reposted
}
# kind=label wording=as-is
role-listing-age-still-listed-at-the-last = Still listed at the last scan
# kind=aria wording=as-is
role-listing-age-events = Events

## features/job-detail/PlaceSetSection.tsx
# kind=sentence
role-place-set-section-could-not-load-this-role = Couldn't load this role's other places. Try again.
# kind=label wording=as-is
role-place-set-section-you-marked-this-posting-as = You marked this posting as a different role from the same text at other places.
# kind=button wording=as-is
role-place-set-section-undo = Undo
# kind=sentence
role-place-set-section-same-title-and-the-same = Same title and description at each place, apart from local details such as compensation, benefits or legal text, or a few reworded words, so it counts as one role.
# kind=button wording=as-is
role-place-set-section-different-roles = Different roles
# kind=label wording=as-is
role-place-set-section-marked-as-a-different-role = Marked as a different role
# kind=label wording=as-is
role-place-set-section-undo-2 = Undo
# kind=toast
role-place-set-section-could-not-record-the-verdict = Couldn't save your choice. { $message }
# kind=aria wording=as-is
role-place-set-section-also-listed-in = Also listed in
# kind=label wording=as-is
role-place-set-section-same-place = Same place
# kind=label wording=as-is
role-place-set-section-place-not-stated = Place not stated
# kind=label wording=as-is
role-place-set-section-listed = · listed { $listed_since }
# kind=status note="Beside a sibling posting: the base band it states, where it differs from this posting's"
role-place-set-section-states-pay = · posts { $range }
# kind=status note="Beside a sibling posting that states no pay while this posting states a band"
role-place-set-section-states-no-pay = · posts no range
# kind=sentence wording=as-is
role-place-set-section-a-second-posting-at-the = A second posting at the same place is the role listed again.
# kind=sentence wording=as-is
role-place-set-section-the-employer-files-them-all = The employer files them all under { $employer_label }.
# kind=label wording=as-is
role-place-set-section-other-places = { $count ->
    [one] 1 other place
   *[other] { $otherPlaces } other places
}
# kind=label wording=as-is
role-place-set-section-times-here = { $value } times here
# kind=label wording=as-is
role-place-set-section-also-listed-in-and = Also listed in { $places }, and { $times }
# kind=label wording=as-is
role-place-set-section-listed-2 = Listed { $times }
# kind=label wording=as-is
role-place-set-section-also-listed-in-2 = Also listed in { $places }

## features/job-detail/PostingReality.tsx
# kind=label wording=as-is
role-posting-reality-of-signs = { $length } of { $criteria_total } signs · { $sTANDING_HEDGE }

## features/job-detail/TwinDeck.tsx
# kind=sentence
role-twin-deck-could-not-load-twin-postings = Couldn't load related roles. Try again.
# kind=label wording=as-is
role-twin-deck-separate-roles-with-closely-related = Separate roles with closely related work
# kind=label
role-twin-deck-req = ID { $id } · { $value }
# kind=label wording=as-is
role-twin-deck-via-a-related-group-not = Via a related group · not directly related
# kind=label
role-twin-deck-req-2 = { $title } · ID { $id }
# kind=button wording=as-is
role-twin-deck-compare-with-related-roles = Compare with related roles
# kind=aria wording=as-is
role-twin-deck-related-roles = Related roles
# kind=label wording=as-is
role-twin-deck-has-related-roles = { $count ->
    [one] Has a related role
   *[other] Has { $length } related roles
}
# kind=label wording=as-is
role-twin-deck-location-not-listed = location not listed

## features/job-detail/applyAsk.ts
# kind=label
role-apply-ask-nothing-beyond-your-resume = Nothing beyond your CV
# kind=label note="How many questions applying asks beyond name, contact and resume"
role-apply-ask-questions = { $count ->
    [one] { $count } question
   *[other] { $count } questions
}
# kind=label note="How many of those questions want a written answer"
role-apply-ask-written-answers = { $count ->
    [one] { $count } written answer
   *[other] { $count } written answers
}
# kind=toast
role-apply-ask-asks-your-expected-pay = asks for your expected compensation

## features/job-detail/JobRequirementsPanel.tsx
# kind=label
role-job-requirements-panel-evidence = { $display } quotes

## features/job-detail/LineageDiff.tsx
# kind=toast wording=as-is
role-lineage-diff-added = added { $join }
# kind=toast wording=as-is
role-lineage-diff-removed = removed { $join }

## features/job-detail/ListingAge.tsx
# kind=label wording=as-is
role-listing-age-changed = { $choice ->
    [yes] { $field } changed { $count } times
   *[no] { $field } changed
}

## features/job-detail/JobCompPanel.tsx
# kind=tooltip
role-job-comp-panel-the-posted-band-does-not = { $sPLIT_TITLE }. The posted range doesn't match that level, so treat the split as an estimate

## A posting's status code, said.
# kind=label wording=as-is
role-job-status-open = open
# kind=label wording=as-is
role-job-status-closed = closed

## The base-only estimate
# kind=heading note="Heading over a yearly base salary worked out from the posting's hourly or monthly rate"
role-job-comp-panel-base-from-posted-rate = Base salary from the posted rate
# kind=heading note="Under that yearly figure: the rate as the posting gives it, with its unit; at 40 hours a week for an hourly rate"
role-job-comp-panel-posted-as = { $choice ->
    [hour] Posted as { $rate }, full time
   *[other] Posted as { $rate }
}
# kind=heading note="Heading over a posted range the employer calls on-target earnings: base plus commission at target, no equity"
role-job-comp-panel-on-target-earnings = On-target earnings (base + commission)
# kind=label
role-job-comp-panel-estimated-base = Estimated base salary
# kind=sentence note="Under an estimated base salary, the only figure known"
role-job-comp-panel-base-only = Bonus and equity unknown.

## Who supplied the split
# kind=sentence
role-job-comp-panel-split-from-roleband = { $choice ->
    [yes] Split from built-in data, as of { $date }.
   *[no] Split from built-in data.
}
# kind=sentence
role-job-comp-panel-split-from-plugin = { $choice ->
    [yes] Split from { $plugin }, as of { $date }.
   *[no] Split from { $plugin }.
}
