## The offer an application holds (features/applications/OfferSection.tsx and
## OfferDialog.tsx): its terms, the pay the posting states and the pay
## estimated for the role, kept apart, and the person's negotiation notes.

## The block in the Workspace
# kind=heading
offers-block = Offer
# kind=tooltip note="What the Offer block holds, under its name in the Workspace's add menu"
offers-block-about = The terms against this role's compensation, and your notes
# kind=empty note="The Offer block while the role has no offer recorded"
offers-none = No offer recorded yet.
# kind=button
offers-record = Record the offer
# kind=sentence note="Under the empty Offer block when the Stock tab's calculator keeps an offer of its own; the button after it makes that offer this role's"
offers-stock-held = The Stock tab holds an offer you worked out there.
# kind=button note="Makes the Stock tab's offer this role's offer"
offers-use-stock = Use that offer
# kind=heading note="In the Offer block when the offers could not be read; Try again follows"
offers-load-failed = Couldn't load the offer
# kind=status note="While the Offer block reads the offers"
offers-loading = Reading the offer…
# kind=button
offers-retry = Try again
# kind=button
offers-edit = Edit
# kind=label note="Before the menu that picks another offer to read beside this one"
offers-compare = Compare with
# kind=label note="The compare menu's first choice: this offer alone"
offers-compare-none = No other offer
# kind=label note="An offer in the compare menu or a column head: the Stock tab's own offer, which belongs to no role"
offers-stock-offer = Stock tab offer
# kind=label note="An application's offer in the compare menu: its company, then the role's title"
offers-compare-role = { $company } · { $title }

## The figures, one row each; a column per offer
# kind=label
offers-base = Base
# kind=label
offers-bonus = Target bonus
# kind=label note="The grant's value for one year, on average over its vesting"
offers-equity = Equity a year
# kind=label note="Base, target bonus and a year of equity, without the sign-on"
offers-total = Total compensation a year
# kind=label
offers-starts = Starts
# kind=label
offers-expires = Expires
# kind=status note="A target bonus: $amount is the money, $pct the percent of base"
offers-bonus-value = { $amount } ({ $pct }%)
# kind=status note="A target bonus whose base is not given, so only its percent of base is known"
offers-bonus-share = { $pct }% of base
# kind=status note="An offer's equity that cannot be valued yet, and what it needs; $currency is the offer's currency, which the price per share is in"
offers-equity-missing = { $what ->
    [price] Needs a price per share in { $currency }
    [strike] Needs the strike price
    [valuation] Needs the company's valuation
   *[share_count] Needs the share count
}
# kind=status note="Under the equity when the person gave no vesting schedule"
offers-vesting-assumed = Even vesting assumed
# kind=status note="Under a private company's equity: which of the valuations the person keeps values it"
offers-valued = { $valued ->
    [entered] At the valuation you test
   *[priced] At the grant's valuation
}
# kind=status note="An offer's deadline still ahead; $days is how many whole days are left"
offers-expires-in = { $days ->
    [0] Within a day
    [one] In { $days } day
   *[other] In { $days } days
}
# kind=status note="An offer whose deadline has passed"
offers-expired = Expired
# kind=status note="A figure the offer does not state"
offers-not-given = Not given

## The evidence: what the posting states, and what is estimated, never mixed
# kind=heading
offers-stated = Stated in the posting
# kind=heading
offers-estimated = Estimated for this level and place
# kind=status note="Who the estimate is from: RoleBand's own, or a plugin's name"
offers-estimated-by = { $source ->
    [roleband] By RoleBand
   *[other] By { $source }
}
# kind=label note="A range of base salary: the posting's range or the estimate's"
offers-range-base = Base range
# kind=label note="A range of total compensation: the posting's range or the estimate's"
offers-range-total = Total range
# kind=label note="A range the posting calls on-target earnings: base salary plus commission at target, no equity"
offers-range-on-target = On-target earnings range
# kind=status note="Where the offer's figure falls against a range"
offers-position = { $position ->
    [below] Below the range
    [above] Above the range
   *[within] Within the range
}
# kind=status note="The offer's figure against the middle of a range; $amount is the difference"
offers-middle = { $direction ->
    [over] { $amount } over the middle
    [under] { $amount } under the middle
   *[at] At the middle
}
# kind=sentence
offers-stated-none = The posting gives no range.
# kind=sentence note="$currency is the posting's currency, $offer the offer's"
offers-stated-currency = The posting's range is in { $currency } and this offer is in { $offer }, so they aren't compared.
# kind=sentence
offers-stated-period = The posting states a rate, not a yearly figure, so it isn't compared.
# kind=sentence
offers-stated-basis = The posting doesn't say whether its range is base salary or total compensation, so it isn't compared.
# kind=sentence note="The offer lacks the figure a range, the posting's or the estimate's, is compared with"
offers-stated-missing = { $figure ->
    [total] Add the offer's base, bonus and equity to compare it.
    [on_target] Add the offer's base and bonus to compare it.
   *[base] Add the offer's base to compare it.
}
# kind=sentence
offers-estimated-none = There's no estimate for this role yet.
# kind=sentence
offers-estimated-unplaced = This role's level is a guess, so the estimate isn't compared.
# kind=sentence note="The estimate is pay for another job family than this role's, such as engineering pay for a recruiter"
offers-estimated-borrowed = This estimate is another discipline's pay, so it isn't compared.
# kind=sentence note="$currency is the estimate's currency, $offer the offer's"
offers-estimated-currency = The estimate is in { $currency } and this offer is in { $offer }, so they aren't compared.
# kind=sentence note="In the column of the Stock tab's offer, which belongs to no role"
offers-no-role = This offer belongs to no role, so there's no compensation to read it against.

## Negotiation notes
# kind=label
offers-notes = Negotiation notes
# kind=sentence note="The notes field's hint while it is empty"
offers-notes-hint = What you'll ask for, and the figures you'll cite.
# kind=error note="A notes save the engine refused; the notes stay as typed, and leaving the field saves them again"
offers-notes-failed = Your notes weren't saved. Try again.

## Removing the offer
# kind=button
offers-remove = Remove
# kind=label
offers-remove-confirm = Remove this offer?
# kind=button
offers-remove-keep = Keep it

## The form
# kind=heading
offers-dialog-new = New offer
# kind=heading
offers-dialog-edit = Edit the offer
# kind=status note="Under the form's title: the role the offer is for"
offers-dialog-for = { $title } at { $company }
# kind=label
offers-field-currency = Currency
# kind=label
offers-field-base = Base a year
# kind=label
offers-field-bonus = Target bonus, %
# kind=label
offers-field-sign-on-first = Sign-on, year 1
# kind=label
offers-field-sign-on-second = Sign-on, year 2
# kind=label
offers-field-vehicle = Equity
# kind=label
offers-vehicle-rsu = RSUs
# kind=label
offers-vehicle-options = Options
# kind=label
offers-field-unit = Grant in
# kind=label note="A grant stated as an amount of money"
offers-unit-money = Money
# kind=label note="A grant stated as a number of shares or options"
offers-unit-shares = Shares
# kind=label
offers-field-grant = Grant
# kind=label
offers-field-strike = Strike price
# kind=label
offers-field-price = Price per share
# kind=label
offers-field-listed = Publicly traded
# kind=label
offers-field-vesting = Vesting by year, %
# kind=aria note="One year's field of the vesting schedule"
offers-field-vesting-year = Year { $year }
# kind=label
offers-field-start = Start date
# kind=label
offers-field-expires = Decide by
# kind=status note="A date field with no day picked yet"
offers-day-none = No day yet
# kind=status note="Under a figure that is not a number of 0 or more"
offers-figure-invalid = A number, 0 or more
# kind=status note="Under a figure above the most the offer holds: a bonus over 1,000%, a year vesting over 100%"
offers-figure-most = At most { $most }
# kind=status note="Under a currency that is not three letters"
offers-currency-invalid = Three letters, such as USD
# kind=button
offers-save = Save
# kind=button
offers-cancel = Cancel
# kind=error note="A save of the offer the engine refused or did not answer; the form stays open with what was typed"
offers-save-failed = The offer wasn't saved. Try again.
