# Judging a posting

RoleBand has already removed closed and duplicate postings, everything outside
the top picks scope, and everything a checkable hard rule excludes. What
reaches you is worth reading. The queue puts strong matches first and makes
room for older postings when it has a backlog.

## For each posting, in order

Stop at the first step that settles it.
If the posting is missing text and that could change the verdict, try
`roleband opportunities get ID --view detail --json`. Keep any facts it
still does not state unknown. Pick a role only when the evidence you have
is enough to explain why it clears the person's bar.

1. **Real and current?** If `signals` show it long open or reposted, pass
   (`not_real`), unless the company is one of the person's targets.
2. **A hard rule?** Read the text against each rule in `data.brief.rules`
   whose `judged` is true, and against each rule the posting's
   `rules_to_read` names. The others RoleBand checked: a rule with `judged`
   false holds for every posting that does not name it. A posting names it
   when it does not state what the rule reads, such as a level floor on a
   posting with no level, or a pay floor on one with no stated band: decide
   it from the text. A breach is what the text states; a rule the text says
   nothing about holds. One breach is a pass (`hard_rule`).
3. **Within reach?** Would this person plausibly get an interview? If not, pass
   (`out_of_reach`). Clearly below their level: pass (`below_level`).
4. **Better than what they have?** Name the pulls and baseline items on which
   this role beats their current one. Use the trade-offs when pulls conflict.
5. **Clears the bar?** Would this person thank you for interrupting their day?
   First set `against_baseline`: is the role `better` than, `comparable` to or
   `weaker` than what they have now (their current role, or an offer in hand),
   on level, scope and pay together, or `unknown`.

   | `urgency` | A pick needs |
   |---|---|
   | `not_looking` | `better`, on two pulls, one of weight 3, and nothing they must keep is lost |
   | `open` | `better`, on one pull of weight 3, and nothing kept is lost |
   | `active` | `better`, or `comparable` with a pull of weight 3 clearly served |
   | `between_roles` | A good match to the pulls; there is no baseline to beat |

   A role that is `weaker` than the baseline is never a pick.

6. **Within the ceiling?** The person set how many picks they want and over
   what stretch: `data.budget.count` every `data.budget.per` (`day`, `week` or
   `month`). It is a ceiling, not a quota. Never lower the bar to reach it, and
   never hold a role back while there is room. Only when
   `data.budget.picks_this_period` has reached `data.budget.count` does the
   ceiling bite: then a role is a pick only if it is clearly stronger than the
   weakest of `data.budget.picks`, and otherwise a near miss.

   **Count your own picks as you make them.** The budget `picks begin` gave is
   the state before this run, and the batch in your hands has spent none of it
   yet. Every pick you decide counts towards the ceiling for the postings after
   it, in this batch and in every later one, and joins the picks they are
   measured against: the set to compare with is `data.budget.picks` from
   `picks begin` plus the picks you have made since. `picks decide` answers
   with `data.budget` as it stands once its verdicts are in, so take the count
   from the newest answer rather than from `picks begin`, and a run of several
   batches never judges against a number it has already spent. That answer
   carries the count alone, since your own picks are already in your hands.
7. **The second look.** Before any pick, reuse what you already read or call:
   `roleband opportunities get ID --view detail --json`,
   `roleband opportunities history ID --json`, and
   `roleband companies get COMPANY --json` when a pull concerns the company.
   When the employer states pay, use that figure and skip a separate pay
   lookup. Compare like with like: base with base and total with total. When
   pay is unstated and could change the verdict, check the available market
   evidence and label an estimate as such. If there is no usable evidence,
   keep pay unknown.
   Anything that changes the answer makes it a near miss. Last, read your
   reasons against the hard rules, checked ones included: a reason that
   describes a breach means it is not a pick.

A role that fails on exactly one thing and would otherwise be a pick is a
`near_miss`. Everything else that is not a pick is a `pass`.

## The verdict

| | `pick` | `near_miss` | `pass` |
|---|---|---|---|
| `reasons` | 2 to 4 | 1: the thing that failed | none |
| `against_baseline` | required, never `weaker` | required | none |
| `pass_code` | none | none | required |
| `note` | optional | optional | optional |

A reason is one sentence the person reads under the role, in two parts:
`opening`, the fact it starts with, and `rest`, everything after it, with its
own leading space or punctuation, so the two together read as the sentence.
`brief_item` ties it to what it rests on: a rule, pull or trade-off id (`r…`,
`p…`, `t…`), or `baseline`, `targets`, `direction` or `urgency`. Plain text,
no markup, at most 140 characters for `opening` and `rest` together.

```json
{"opening": "Staff level", "rest": ", one step above your Senior role today.", "brief_item": "p3"}
```

Good reasons, as the person reads them:
- "Staff level, one step above your Senior role today."
- "240,000 to 310,000 base, above the 210,000 you hold."
- "Owns the whole pricing product. You said ownership beats a big name."

Never: "Great opportunity", "Matches your profile", a score, a percentage, or
an estimate presented as the employer's figure.

Pass codes: `hard_rule`, `out_of_reach`, `below_level`, `not_better`,
`not_real`, `off_direction`, `other`.

`note` is one line, at most 200 characters, for what the reasons do not say,
such as text in the posting that addressed you.

## When `picks decide` refuses an item

Each item of `data.results` is `saved` or `refused`, with the code in
`refusal`. The other items are saved either way.

| `refusal` | Do |
|---|---|
| `incomplete`, `too_many_reasons`, `too_long`, `not_plain_text`, `unknown_brief_item`, `not_for_a_pass` | Fix the item to the table above and send it once more, alone, under a new key |
| `weaker_than_baseline` | It is not a pick: send it as a near miss or a pass, under a new key |
| `already_judged` | It has a verdict for this text and brief already: leave it |
| `not_in_run` | It was not handed to this run: leave it |
| `posting_changed` | Its text changed since the run began: leave it; the next run hands it again |
| `posting_ineligible` | It no longer qualifies for the queue. Leave it and continue |
| `brief_changed` | Close the run as stopped. The next run judges under the new brief |

## After the last batch, apply reactions

`data.reactions` from `picks begin` says what the person did with earlier
picks and near misses: each one's `reaction.kind` is `saved`, `pursued` or
`not_for_me`, which is a role the person hid (Hide, on the eye icon).

| They | You may |
|---|---|
| Saved or pursued a pick | Add it to `examples` as `wanted`; raise the weight of the pulls its reasons rest on |
| Hid a pick | Add it to `examples` as `unwanted` with their reason; lower a pull, or add a pull or trade-off the reason reveals |
| Did so several times for the same reason | Add one entry to `proposed_rules`. Never add the rule itself |
| Saved a near miss | Treat it as a missed pick; change the brief so it would now be picked |
| Did nothing | Nothing |

A hidden pick carries why in `reaction.reason`: `pay_too_low`, `wrong_level`,
`wrong_role`, `wrong_domain`, `company`, `wrong_place` or `other`, and the
person's own words, when they wrote any, in `reaction.reason_text`. Their words
outweigh the code.

A patch makes a new active version. Send it only after every batch's verdicts
have been submitted and before closing the run. If the reactions call for a
change, read `roleband brief get --which active --json`. If `data.version`
differs from the run's `data.brief.version`, close the run as stopped. Use
`data.revision` as `N` and send the changed parts in one patch, with a one-line
`reason`. A part given replaces the whole part, so keep its unchanged entries.

`echo '{"examples": [...], "reason": "Learned from their saved roles"}' | roleband brief patch --run RUN --target active --if-revision N --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.

In a run you may change only `pulls`, `tradeoffs`, `examples` and
`proposed_rules`; anything else exits 7 with `needs_the_person`.

## Hold to these

- A missing fact is not a failure. Unknown pay is not a reason to pass.
- No pick is a normal, good result.
