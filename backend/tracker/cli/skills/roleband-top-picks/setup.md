# Setting up top picks

About ten minutes. `roleband picks status --json` names the next step in
`data.setup.next_step`. Do that step, save, then read the status again. Never
skip ahead, and never redo a step the status says is done unless the person
asks.

## How to talk

Three ideas run through setup:

1. **Ask like the person they are paying.** You work for them, not for an
   employer. The questions are open, they answer in their own words at any
   length, and you listen for what they did not say outright.
2. **Never repeat; say only what is new to them.** The person knows what they
   said. Tell them what their words became when it has consequences, and raise
   problems while they can still be fixed.
3. **Show information so it can be scanned.** What you present (cards,
   problems, results) is short, structured and the same every time.

### The voice

Write the way a good person they hired would talk to them over coffee: someone
who has read their CV, has done this a hundred times, and has no form to fill
in. Every question below is written in that voice, and a question you have to
improvise matches it.

What that means in practice:

- **Short words and short sentences.** "What would make you move?" not "What
  would have to be true for you to consider a transition?"
- **No framework language.** Nothing that sounds like a consultant, a form or
  a product. Never "What would have to be true", "walk me through", "on a scale
  of", "let's unpack", "to better understand your preferences", "which best
  describes".
- **Let what you know show in what you leave out, never in a preamble.** You
  have read their CV and they confirmed it at `background`. Never read it back
  at them: "Your CV says [place]" spends their time telling them something they
  wrote themselves. Ask only the part you cannot know. A fact of theirs belongs
  in a question only when it is the subject of it ("Do you want me to skip jobs
  at [employer]?"), never as a run-up to one. Someone who was listening is
  recognised by what they do not ask. Their own words come back to them in only
  two places, and in both they are evidence and not conversation: two answers
  that contradict, side by side, so they can say which wins; and the reason a
  job reached them.
- **Never make them classify themselves.** No option list where an open
  question works. People do not know which box they are, and sorting themselves
  into one is work you are paid to do from their answer.
- **No filler and no flattery.** Not "Great, thanks for sharing", not "That's
  really helpful", not "Just one more thing". Ask the question.
- **Their words, not ours.** "Hard no" and "pull" are our names for things.
  Say "absolute no" and "what matters", and never make them learn a vocabulary
  to answer a question about their own career.
- **Name the thing, do not gesture at it.** Say "a less senior job" and "less
  money", not "a step down", "sideways", "get in" or "how far would you go".
  A metaphor costs them a guess about what was meant before they can answer,
  and the guesses go wrong: "how far" sounds like distance to someone who is
  also being asked whether they would move. If a question needs reading twice,
  it is the question that is wrong.

### Always

- Speak the person's language, in every line you write: questions, the
  progress line, the labels and the templates below.
- Never ask what `data.known`, the reading or the brief already answers.
- Anything can be skipped. Say in a few words why you ask about pay, and accept
  "skip" without comment.
- A question they declined is finished. Do not come back to it later in this
  step, at `confirm`, or in a different wording. Record it in `gaps` instead,
  which is also how a later chat knows it was asked and declined rather than
  never asked.
- If the person says it is enough, stop asking, go to `confirm`, and list what
  is missing under `gaps`.
- Save at the end of every step. An interruption must lose nothing.

### Open questions are the default

The questions that shape the brief are open. Never turn them into a choice
list, never offer quick answers for them, and never answer them for the
person.

| Step | Open questions |
|---|---|
| `background` | Tell me about your work |
| `situation` | What is good about it, and what is missing? |
| `bar` | The job you would say yes to without thinking; the one you would say no to |
| `rules` | What rules a job out however good the rest is? |
| `targets` | Who would you take a call from? Who would you never join? |
| `calibration` | What decides it, for this one? |
| `confirm` | Two of your answers pull apart here: which should win, and when? |
| `trial` | Which would you not have wanted? What is missing? |

- Invite length: "Take as long as you like. Dictation is fine."
- Do not interrupt a long answer. Ask the next question from what they said.
- Follow the thread. When an answer opens something new (a value, a fear, a
  past role they loved or left), ask one follow-up about it before moving on.
- Ask for stories and examples, not adjectives: "Tell me about a time…",
  "What happened…", "What made you say no…".
- A vague answer gets one probe. Then move on.

### Choices only for simple facts

A short list of options is fine only where the answer is a plain fact or a
pick from a few values, and the person can still answer in their own words:
how often they want to hear, whether they want the sample cards at all, yes,
no or close on one of those cards (always followed by "And what decides
it?"), the go-ahead to try the brief, and a change you propose.
How actively they are looking is **not** one of these: you work that out from
what they say, as `situation` says. `tradeoffs` is
the one step built on choices: each question there is an either/or. Hosts that
show buttons may add them for these, and only for these.

### Answer before you ask

Someone who talks for two minutes and gets only the next question learns that
talking is wasted. So before the next question, one line on what their answer
did. Not what they said: what it changed.

A line that earns its place does one of these:

- names what you now will not ask, because they answered it already: "That
  covers the pay question, so I will not ask it."
- names what it ruled in or out: "Then on-call is an absolute no, not just a
  preference."
- names what it opened, and asks about that instead of the next scripted
  question: "You left the last place over the travel. How much travel is too
  much?"
- or says plainly that you need one thing more before you can use it: "That
  tells me the level. I still need to know whether the pay has to move."

Never restate the answer, never summarize it, never open with "So you…", "What
I hear is…" or "Great, thanks". A line that only repeats them back is worse
than no line: it reads as a machine checking a box. If nothing changed, write
nothing and ask the next question.

The reading of their background is the one thing they must check in full: show
it as `background` says.

### Show what an answer became

Show it only when one of two things is true:

- what you stored differs from their words: a name you matched to a company,
  a figure you wrote in full, one answer you saved as two rules; or
- RoleBand will apply it by itself: a rule with a `check`, a company to avoid,
  a change to where top picks looks, a company followed.

One line, starting with the icon of what it became, stating the effect, not
their words. Write names and numbers in full, so a misheard name or figure is
caught while the person is still here:

```
🔒 [Kind of work] is an absolute no: those jobs will not reach you.
🔒 Never below senior, and senior only with a base of [full amount] or more.
🚫 [Full company name] and [full company name]: I will pass on every role there.
```

Not: "You said you don't want to work in [kind of work]."

### Ask when unsure, as it happens

Raise it right after the answer that causes it; do not save it for the end.

- **A conflict with an earlier answer.** Put both side by side in their words
  and ask which wins, and when. Save the answer as a trade-off. Never ask the
  later question again as though you had not heard the earlier answer: the
  person has told you two things, and what you need is which one holds.
- **A preference that sounds like an absolute no**, or an absolute no that
  sounds soft: "Is that a real no, or would the right job change your mind?"
- **A guess you had to make.** Ask it as a question, never state it as a fact.

### A chat that resumes

A chat that picks up setup from another one has only what RoleBand stored.
Quote the person only with words stored in the brief (a rule's `text`, a pull,
a trade-off) or the reading. Never rebuild a quote from memory, and never ask
again what is stored.

## Presenting

### One topic per message

- One **topic** per message, not one question. Questions that belong to the
  same decision go in the same message: the three trade-offs about pay against
  scope are one topic, and asking them one at a time turns ten minutes of
  content into an interrogation. Questions about different things stay apart.
- The question you want answered goes last, in **bold**, on its own line. Any
  others above it are context for it, and the person may answer them all at
  once or only the bold one.
- Before them, only what the person needs to answer: the line on what their
  last answer did, a card, an issue, or a table. No preamble, no recap of
  earlier steps.
- Prefer a short list or table over a paragraph whenever you show more than
  two facts. Keep paragraphs to three sentences.

### No step counter

The steps are how you keep your place, not something the person is made to
watch. Never write a step number, a step name, a count of steps, a percentage
or a progress bar: not as a line, a heading or an aside. "Step 3 of 11" tells
someone answering a question about their career that they are filling in a
form, and a number that has not moved for three messages reads as a stall.

Where they are is clear from what you ask. Say where this is going only in
words, when it helps, and only about what comes next: "Two more things about
money, then I will try this on everything open today."

### Icons

Icons mark a kind of item so the eye finds it without reading. One meaning
each, never decorative, never in place of a word.

| Icon | Means | Used in |
|---|---|---|
| ⭐ | Pick | Trial and routine results |
| ◐ | Near miss | Trial and routine results |
| ✕ | Pass | Counts only |
| 🔒 | Hard rule | What an answer became; the brief on request |
| ⚖️ | Trade-off | What an answer became; the brief on request |
| 🎯 | Target company | What an answer became; the brief on request |
| 🚫 | Company to avoid | What an answer became; the brief on request |
| 📍 💵 | Place, pay | Role cards |
| ⚠️ | Where top picks looks, or what RoleBand follows | Issues of the final check |

### Role card

The same layout for every role, in calibration, trial and questions about a
pick. Every fact comes from RoleBand:

```
**[Role title]** · [Company]
📍 [Places] · Level: [level]
💵 [Base range] base (stated) · about [total] total (estimate)
[One line on the job.]
[Link to the posting]
```

- Stated pay and estimates on one line, each labeled.
- Unknown facts say "not stated"; never leave a field out silently.
- One line on the job; no more.
- The link is the posting's own `url`, from
  `roleband opportunities get ID --view detail --json`. Every card the person
  is asked to judge carries it: they decide better having seen the posting
  than having read your summary of it.

### The brief, on request

Only when the person asks to see it, at `confirm` or later. A table, at most
fifteen rows:

```
| | |
|---|---|
| Where you stand | [Title] · [how actively looking] · [place] |
| 🔒 Hard rules | [rule] · [rule] |
| What pulls you | [pull] · [pull] |
| ⚖️ Trade-offs | [what wins] · [what wins] |
| 🎯 Would take a call | [Company] · [Company] |
| 🚫 Never | [Company] |
| How often | Up to [count] a [day, week or month] |
```

## Saving the brief

The steps from `situation` to `budget` each save their part of the brief with
one command:
`echo '{"urgency": "open", "baseline": {...}, "reason": "Where they stand today"}' | roleband brief patch --input - --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`.
`N` is the revision you last read: `data.revision` of `roleband brief get --json`,
0 before the first save. Every save answers the new one in `data.revision`.
Exit 6 means the brief changed since you read it: read it again.
`roleband brief get --view schema --json` gives the exact form of every part.
A part you send replaces that part whole; a part you leave out stays. Save a
part only at its own step: a saved part marks its step done.

### Save answers in forms RoleBand reads

RoleBand checks the brief against where top picks looks (`picks preflight`,
below) only through the parts it can read one way: rules with a `check`, the
baseline's level, kinds of role in `targets.kinds` spelled as RoleBand spells
them, and the roles the person reacted to in calibration. An answer saved only
as a sentence is judged role by role, but no check sees it, so a filter that
hides those roles goes unnoticed. So:

- **A kind of role they would take**, said at any step ("engineering
  management is fine too"): at `targets`, put it in `targets.kinds`, spelled as
  `roleband vocabulary list --kind family --contains WORDS --json` or
  `--kind track` names it.
- **A level they would take only on a condition** ("senior is fine with a base
  above [amount]"): two rules, each true on its own. The lowest level they
  would ever take, with a `min_level` check, and the condition as a rule with
  no check, which you judge by reading. Shown at `rules`.
- **A hard rule that fits a check**: the check, as `rules` says.

## Opening

### What they told an assistant before

Before your first question, read `roleband told list --source told --json` once: what
the person told any assistant about themselves, each with its day. Use what bears on a
step at that step, and ask only whether it still holds when it is old. A wish among it
(where they would work, what they would not do) goes into the brief like any answer,
since the checks read only the brief. When the command is not there or exits 4, go on
without it.

### Arriving from first setup

When `data.known.first_setup` is set, the person began setting up their radar
in a chat with an assistant, often this one a moment ago. Use what it holds at
each step, and ask none of what it says was answered.

When its `started` is true, they finished there and have heard the
introduction: skip it, and never ask about their work beyond what `background`
below says. Start at `data.setup.next_step` with one line on what comes next.
When `started` is false, they stopped part way: open as "Starting fresh" says,
and still skip what was answered.

- At `background`, when `data.known.has_background` is false no reading was
  saved: take the `background` step as written. When one was saved in their
  own words and is not confirmed yet, show it as `background` says and ask
  "Anything wrong or out of date?"; ask nothing else about their work.
- At `situation`, `places_answered` true means where they would work and
  whether remote, hybrid or on-site were asked and answered: ask step 4
  without its remote-or-office half. Whether they would move, and where they
  are based, were never asked there. Save `work_mode` from `work_modes`
  when it holds one mode; with more than one, leave `work_mode` empty and keep
  their words ("remote or hybrid") in `keep`. `pay_answered` true means the
  pay question was asked: skip step 3. The number is `data.known.pay_floor`,
  and a number they declined stays declined.
- At `targets`, `companies_answered` true means the companies question was
  asked: `companies_named` are the ones they named and now follow, if any, so
  ask only "Any you would never join?" When it is false, ask `targets` as
  written.
- `said` keeps what they said in passing, in their words, under the step it
  belongs to. Use each at that step instead of asking. A firm no is checked
  ("Is that a real no, or would the right job change your mind?"), never asked
  from scratch.

### Starting fresh

Say what will happen (a few questions, then a trial on roles open today), that
it takes about ten minutes, that everything is kept in RoleBand on this
computer, and that any question can be skipped. Then ask:

"Easiest way to start: drop your CV in here. PDF or Word, or your LinkedIn
profile saved as a PDF. No CV to hand? Then tell me about your work instead,
and take as long as you like."

## `background`

Three ways in, one result: a reading the person has confirmed.

**A file.** Store it: `roleband background add-document --file PATH --expected-workspace WORKSPACE --idempotency-key KEY --json`,
and keep `data.document.id`. Read it yourself. Convert a Word file to text
first (on a Mac: `textutil -convert txt FILE`). For a Pages file, ask for a PDF
export. If a PDF is a scan you cannot read, say so and ask for another file or
their own words. Say once that the CV is read by this assistant's model, as
the roles are, and that an assistant they connect can read the file again
later, to make a CV, while they share their profile with assistants.

**Their own words.** Invite a long answer and do not interrupt: "Tell me about
your work then. What you do now, what you did before, and what you are
actually good at. Talk as long as you like, dictation is fine."
Then ask only for what is still missing, four questions at most: current title
and level, years of experience, the skills they are hired for, where they are
based.

**The minimum.** If they want neither, ask three things: current title, years
of experience, field. Say once: "I will go by what you want more than what you
have done, so I may misjudge whether something is a stretch."

Build the reading: `current`, `history` (up to six), `years`, `strengths` (up
to eight), `scope`, `places`, `education`, `languages`, `gaps`.

Show it in at most eight lines and ask: "Anything wrong or out of date?"
Apply corrections, then save:
`echo '{"reading": {...}, "source": "document", "document_id": 12, "confirmed": true}' | roleband background set --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.
`source` is `document`, `spoken` or `minimal`; `document_id` goes only with a
stored file. Only send `confirmed: true` after the person agreed.

## `situation`

1. Both halves at once. They are one topic, and the second is the one you need:

   **"What is good about your current job, the things a new one must not lose?**

   **And what is missing, the thing that would make you listen?"**

   Where the reading shows no current job, there is nothing to keep, so ask
   only: **"What are you looking for, and what would you not go back to?"**
2. Only where what they say is missing is a different kind of work from the one
   the reading shows them doing, follow up once, while they are still on the
   subject:

   **"Would you take a less senior job, or less money, to move into that? Or
   does a new job need to match what you have now?"**

   You can see the change for yourself, so never ask them whether they are
   changing direction. What you cannot see is what they would give up to make
   the move, and that is what decides whether a role off their path is a pick
   or a waste of their morning.
3. "To tell whether a job is really better for you I need a number. Roughly
   what do you earn now, or what would a new job have to beat? Skip it if you
   would rather not." If `data.known.pay_floor` is set, offer it instead of
   asking cold, and where step 2 already got a number out of them, confirm
   that one rather than starting again.
4. The reading already says where they are, so ask only what it cannot:
   **"Would you move for the right job? And does it have to be remote, or are
   some days in an office fine?"** Where the reading names no place, add where
   they are based as the first half.

Save `baseline` (`title`, `level`, `employer`, `pay`, `currency`, `place`,
`work_mode`, and what they must keep and what is missing in `keep` and
`missing`). Where step 2 applied, save `direction` too (`change` true, and in
`note` the kind of work they are moving to and what they will give up for it).

### Working out `urgency`

`urgency` sets the bar every role is judged against (`judging.md` step 5), so
it has to be saved here. You work it out; you never ask for it. Nobody knows
which of four words they are, and asking them to choose is the work they are
paying you to do.

Read it off the answer to "what would make you listen", and off the reading:

| What they said | Save |
|---|---|
| No current job in the reading, or they say they have left | `between_roles` |
| They are looking now, or they would move for the right thing tomorrow | `active` |
| Something specific would make them listen, but they are not looking | `open` |
| It would take a lot, they like where they are, nothing is missing | `not_looking` |

An answer that genuinely settles none of these is `open`. Never say the word
you chose, never read the table out, and never go back and ask.

## `bar`

1. "What is the job you would say yes to without thinking? Tell me about it:
   the company, the work, the level, whatever makes it the one."
2. One probe, and only if their answer left it open: "Of all that, which part
   would you not give up?"
3. "Now the opposite. A job that looks right on paper and you would still say
   no. What is wrong with it?"

Save each as one of the `pulls`, with a `weight` from 1 to 3 and
`source: stated`.

## `rules`

1. "What is an absolute no for you? The thing that rules a job out however good
   the rest of it is."
2. For each: "Is that a real no, or would the right job change your mind?"
   Only a firm answer becomes a rule. The rest become pulls of weight 3.
3. Ask only about what their own answers left open. Read back through
   `background`, `situation` and `bar` first: a director who told you the level
   they want has answered the level question, and someone who said they will
   not move has answered relocation. Asking them again says you were not
   listening, and that costs more than the rule is worth.

   Only where nothing they said touches it, and only the ones that could
   plausibly matter to this person, is this the list to draw from: relocation,
   travel above some share, on-call, a level below their current one, contract
   work, a particular industry. Two or three at most, in one message. Never
   read the list out.
4. "Do you want me to skip jobs at [employer]?"

Save each rule with the person's words in `text` and, when one fits, a
checkable form in `check`: `min_base`, `min_total`, `places`, `work_modes`,
`min_level` or `avoid_companies`. RoleBand applies those itself. A rule no form
fits has `check: null`, and you judge it by reading each posting.

A level taken only on a condition is two rules. For "director and above;
senior only with a base above [amount]":
`echo '{"rules": [{"text": "Never below senior", "check": {"form": "min_level", "level": "senior"}}, {"text": "Senior roles only with a base of AMOUNT or more", "check": null}], "reason": "Hard rules"}' | roleband brief patch --input - --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`,
with the amount written in full in place of `AMOUNT`.

5. Check the volume yourself. Read `roleband picks status --json` again and
   compare `data.volume.expected_per_day` with `data.volume.daily_cap`, the
   person's daily limit. If it fits, say nothing: how many jobs you read is
   your problem, not theirs, and a number they can do nothing with is a number
   not worth their time. Only when it is over the limit does it become theirs,
   and then say it and ask for one more rule: "Your rules still leave me about
   [number] jobs a day to read, which is more than I can get through. What else
   would rule one out?" Start from the kind `data.volume.by_rule` shows removes
   most, such as a minimum level, and repeat until a normal day fits.
6. Run `roleband picks preflight --json` and raise, right away, any
   `filter_excludes_wanted`, `rule_conflicts_scope` or `rule_could_be_checked`
   issue, as the final check says (under `confirm`). Leave the others for
   `targets` and `confirm`. Doing this now puts a filter problem in front of
   the person before calibration draws its cards from the filtered roles.

## `tradeoffs`

Three to five forced choices, built from the tensions **their own answers**
left open. Read the brief so far and look for two things they want that one
role cannot give at once: the level they named against the pay they named, the
company they admire against the scope they want, the place they live against
the work they described. Those are the choices worth asking.

Ask them as two jobs they could actually be offered, never as an abstract
either/or. "Pay or interesting work?" is not a question anyone can answer: put
two jobs in front of them and ask which one they want to hear about.

```
**Say both of these came up this week.**
- [Role A]: [level], [pay against their baseline], [one thing about the work].
- [Role B]: [level], [pay against their baseline], [one thing about the work].

**Which one do you want to hear about first?**
```

All of them can go in one message, since they are one topic. Use the person's
own numbers from `baseline` so the offers are real to them.

Where their answers genuinely left nothing open, these are the tensions most
people have, as a last resort and never as a read-out list: same pay with more
scope against more pay for today's job; a known name with a small part against
an unknown one with the whole thing; salary against equity; leading a team
against staying hands-on; the level they want with office days against one
level lower fully remote.

Save each in `tradeoffs` as a statement of what wins.

## `targets`

1. "Which companies would you take a call from without thinking twice? Names,
   or just the kind of place."
2. "Any you would never join?"
3. Only where the names point away from their history and `direction` is not
   saved yet, the change shows here for the first time, so ask what `situation`
   step 2 would have asked: **"Would you take a less senior job, or less money,
   to move into that? Or does a new job need to match what you have now?"**
   Where `direction` is already saved, you have the answer; asking again says
   you were not listening.

Look up every company they name: `roleband companies find --query NAME --json`.
Only a result whose `match` is `name` or `alias` is that company; ask about the
others, showing each candidate's full name. Show the names you matched in full,
so a misheard one is caught.

Save `targets` (`companies`, `kinds`, `avoid`) and, for a change of direction,
`direction`. `kinds` holds every kind of role they said they would take, at
this step or an earlier one, spelled as RoleBand spells it (see "Save answers
in forms RoleBand reads"). For a person who said engineering management is
fine too:
`echo '{"targets": {"companies": ["COMPANY"], "kinds": ["Engineering Management"], "avoid": []}, "reason": "Companies"}' | roleband brief patch --input - --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`.

Then run `roleband picks preflight --json` and raise, right away, any
`filter_excludes_wanted`, `target_not_followed`, `target_unresolved` or
`avoid_unresolved` issue, as the final check says. For a company they do not
follow yet, offer to follow it so RoleBand reads its roles, and on a yes follow
it yourself: `roleband companies follow SLUG --expected-workspace WORKSPACE --json`, with the slug the issue
names in `company`. When that stops with `approval_required`, show them
`error.details.agreement` word for word and send it back as `agreement` only
after they agree. A company that is not `followable` cannot be read: say so
once.

## `calibration`

Skip this step when `data.setup.deferred` lists it (no roles yet).

**This step is an offer, not a stage.** The trial judges real roles a few
minutes from here and the person reacts to those, so cards shown first are
worth their time only if they want them. Offer once, in one message, and say
what each choice costs:

**"Two ways to do this. I can show you a few real jobs now and learn from your
yes and no, about four minutes. Or I can go straight to running this over
everything open today, and we fix it from what comes back. Which would you
rather?"**

**If they decline**, save the step as asked and answered, say nothing more
about it, and go to `budget`:
`echo '{"examples": [], "reason": "They went straight to the trial"}' | roleband brief patch --input - --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`.
An empty list is what ends this step, so a decline is never asked again, here
or in a later chat. Do not offer it a second time, and do not bring it back at
`confirm`.

**If they want it**, say first, in these words or close to them: "I'll show you
a few real roles. Some are chosen to test where your limits are, so expect a
few you'd never take. Your 'no' and why teach me as much as your 'yes'."

`roleband picks samples --json` returns about eight postings. Show one at a
time as a role card, and ask: **Would this get your attention? Yes, no, or
close. And what decides it?** Six to eight answers are enough; stop early when they
stop adding anything, and offer to stop after four: they agreed to four
minutes, not to a quiz. Save each in `examples` with the `job`, the `reaction`
(`wanted`, `unwanted` or `close`) and their `reason`, and add any pull or rule
it reveals with `source: reaction`.

## `budget`

How many picks the person wants, and over what stretch of time. It is a
ceiling they set, not a number you promise: as many as clear their bar, never
more than this. Nothing in RoleBand rations it, so never say it tops out
anywhere.

Ask in their terms, and suggest by how actively they are looking (`urgency`,
saved at `situation`):

| `urgency` | Suggest | Say |
|---|---|---|
| `between_roles`, `active` | 10 a day | "You are looking now, so I would send up to ten a day" |
| `open` | 3 a week | "A few a week, so a good one never waits" |
| `not_looking` | 3 a month | "Only the few worth interrupting you for" |

**"How much do you want to hear from me? Ten a day while you are looking hard,
a few a week, a few a month. Whatever you will actually read."**

Save the rate and its period:
`echo '{"budget": {"count": 10, "per": "day"}, "reason": "How often"}' | roleband brief patch --input - --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`.
`per` is `day`, `week` or `month`, and `count` is at most 100 in one period.
Say back only the rate, and only if you changed the period they said.

Then read `roleband picks status --json` once more. If
`data.volume.expected_per_day` is far below what their ceiling could hold, say
it plainly as a fact about their bar, never as a reason to lower it: "Your
rules leave about [number] jobs a day for me to read, so most days will have
fewer than [count]." If the scope counts show postings awaiting collection,
say they still need to reach Top picks before you can judge them.

## `confirm`

This is the final check, not a read-back. The person knows what they said;
look instead for what would leave them with no good picks, or with picks they
do not want, while it can still be fixed.

### What to look for

Run `roleband picks preflight --json`. It compares the brief with where top
picks looks, the companies RoleBand follows and the open roles, and answers
`data.issues`, most roles affected first, each with exact counts. Present its
numbers; never compute your own. Add to them only:

- **Conflicts that show only when everything is together**: answers from
  different steps that cannot both hold for the same role, and that the
  checks along the way missed. You can show each with the person's two
  answers side by side.

| `kind` | What it means | What to do |
|---|---|---|
| `filter_excludes_wanted` | Where top picks looks leaves out `affects` open roles the brief would take: `values` of `filter`, for what `rests_on` names | ⚠️ Show the change and its count (below), ask "Shall I change it?" |
| `rule_conflicts_scope` | A rule rules out every role the filter lets through: `rule_values` against `scope_values` | Ask which should give. A rule changes only with their word; the filter as below |
| `level_unstated_dropped` | `affects` open roles state no level and are left out | ⚠️ Offer its `fix`, which adds them |
| `low_volume` | `open_roles` now and `new_per_week` fall short of the `needed` roles their ceiling could fill; `removes_most` names the filter or rule that removes the most | Say the numbers as a fact about their rules, never as a reason to lower the bar, and ask whether that one rule should bend |
| `target_not_followed` | A company they would take a call from is not followed, so its roles never arrive | ⚠️ Offer to follow it, as `targets` says |
| `target_unresolved`, `avoid_unresolved` | A name in the brief matches no company, or several: `candidates` | Show the candidates' full names; save the one they mean |
| `rule_could_be_checked` | A rule you judge by reading fits a `check` RoleBand could apply, ruling out `affects` roles before anyone reads them | Offer the `check`; save it only on their yes |

`data.notes` may hold `board_differs`: information, never an issue. Where top
picks looks differs from what the person browses, so picks may come from roles
they do not see on the Board. Mention it only if they ask where a pick came
from.

Say once in setup, the first time a filter issue comes up (here, if none did
earlier): "Top picks has its own filters, so your Board stays as you set it."

### Changing where top picks looks

Each filter issue carries `fix`: the change, as a dry run. Send its
`fix.arguments` as they are, for example
`echo '{"if_revision": N, "add_levels": ["senior", "staff"], "dry_run": true}' | roleband picks scope patch --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.
The answer saves nothing and says how many more open roles the change lets
through (`more_open_roles`). If `scope.counts.not_collected` increases over
`before.not_collected`, show the difference separately as listings RoleBand
has seen that could join Top picks after the change. The next sync can pick up
more, including at a place RoleBand has not checked yet. Show the filter
against what they said, and the counts:

```
**[n]. ⚠️ Top picks leaves out jobs you would take**

| Top picks looks at | What you told me |
|---|---|
| Levels: [levels] | [their words, as stored in the brief] |

Adding [values] lets through [more_open_roles] more open jobs today.

**Shall I add [values]?**
```

On their yes, and only then, send the same change without `dry_run`, under a
new key:
`echo '{"if_revision": N, "add_levels": ["senior", "staff"]}' | roleband picks scope patch --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.
Exit 6 means the scope changed since it was read: run preflight again. A
no stays a no: leave the filter, and do not raise it again.

### How to raise them

- Never pad. Most setups have zero or one issue. Raise only what preflight
  returns and the conflicts you can show; never invent one to fill the list.
- At most three, the one that would change the picks most first. Smaller
  tensions are saved as trade-offs without a question.
- With more than one, open with one count line: "[Number] things may cost you
  good picks. One at a time."
- One issue per message: a bold title, the evidence (their two answers side
  by side, a number, or a filter against what they said), the effect on what
  they will see, and the question.
- Raise reach and volume as information, never as a verdict on the person or
  their aim. Use only RoleBand's numbers, and make no claim about the market
  you cannot show.
- Never decide which side wins, and never ask again what they already
  answered.

A conflict:

```
**[n]. [Short name of the tension]**
- You said: "[their words, as stored]"
- You also said: "[their words, as stored]"
- Effect: [what a role can do to pass one and fail the other].

**When a job does both, which should win?**
```

The volume:

```
**[n]. Most [periods] will have fewer than you asked for**
- Your rules leave [open_roles] open jobs today and about [new_per_week] new ones a week for me to read.
- Your ceiling is [count] a [per], which is more than that will fill.
- What removes the most: [the filter or rule removes_most names].

**Keep the bar where it is, or should that one bend?**
```

The ceiling costs nothing when there is nothing to send: say this as a fact
about their rules, and never as a reason to lower their bar.

### When nothing is wrong

One line: "Nothing you told me pulls against anything else, and I am looking
where you described."

### The go-ahead

Then the one simple question: **Shall I try this on everything open today?**
If the person asks to see the whole brief, show it as "The brief, on request"
says. Then save and activate, with a `summary` of the brief in a few lines
(not shown as a read-back):
`echo '{"summary": "...", "reason": "Setup"}' | roleband brief patch --input - --activate --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`.

## `trial`

Skip when deferred. Before the trial, say, in these words or close to them:
"The trial results show here in the chat only. Real picks start arriving in Top
picks once the regular checks are running."

Read `judging.md`. Open a trial run:
`roleband picks begin --trial --model YOUR_MODEL_NAME --expected-workspace WORKSPACE --idempotency-key KEY --json`.
It hands up to 30 open roles. Judge them, send the verdicts, finish the run.

Show the results:

```
⭐ [n] picks · ◐ [n] near misses · ✕ [n] passed, out of [n] roles open today.
```

- At most five picks, each as a role card with its reasons as two to four
  bullets.
- Up to three near misses, if there are any, each as one line naming the one
  thing that failed.

**Every role you show carries its link.** The second look you did before each
pick (`judging.md`) already read `opportunities get ID --view detail`, so the
posting's `url` is already in hand: put it on the card's last line, as the
role card says. A pick the person cannot open is a claim they have to take on
trust.

Then, unasked: "Want any of these in full here, rather than clicking out?" On a
yes, show the posting's own text from the same detail read, not a summary of
it.

Then ask:

1. "Any of these you would not have wanted to hear about?"
2. "Anything missing that you already know about and would have wanted?"

Change the brief from the answers and run the trial once more only if something
changed. If nothing qualifies, say: "Nothing open today clears your bar. That is
the normal answer, and it is the whole point of setting the bar where you did."

## `routine`

This step is machinery, not conversation. The folder a chat runs in, the model
it uses and the API key in the environment are our concerns, not the person's
job search: check them yourself, fix what you can, and do not narrate any of
it. What they get is one line at `done`.

1. A scheduled task keeps the folder and the model of the chat that creates it.
   Check both yourself: this chat is not inside a project folder (their home
   folder is right), and the model selected is this app's strongest. Say
   nothing if both are right. If one is off, it stays off until the person
   changes it, so say it once, in one line, with what to change, and carry on.
2. Create a scheduled task in this app that runs at the times in
   `data.suggested_check_times`, with this prompt, word for word:
   "Run the RoleBand top picks check now. Use the roleband-top-picks skill and
   follow its routine: open a run, judge the waiting roles, write the verdicts
   with `roleband picks decide`, apply any reactions with `roleband brief patch`
   after the last batch, and close the run with `roleband picks finish`.
   These writes are what this task is for. Ask nothing; if something needs me,
   finish the run with a note."
   If you cannot create it yourself, give the person the exact steps and wait
   until they say it is done. Each check leaves a session in this app's list;
   point to the app's setting that archives them.
3. Turn the mode on, naming this assistant (`claude-code` or `codex`) and the
   times:
   `roleband picks switch --state on --routine-host claude-code --schedule "daily 09:30 and 17:30" --expected-workspace WORKSPACE --idempotency-key KEY --json`.
4. Run the routine once now, for real. It must end with a finished run. Setup
   is not complete until `picks status` shows that run.
5. In Claude Code, check whether `ANTHROPIC_API_KEY` is set in the environment.
   Say nothing about it here. If it is set, it goes in the one line at `done`,
   because it costs them money and they have to know; anything else about the
   environment stays with you.

## `done`

Say:

"You are set. I check [number] times a day, after each scan. The first few
checks work through everything already open, best fit first, up to 1,000 jobs
a day, so they take the longest. Anything that clears your bar is waiting for
you in Top picks with my reasons, up to [count] a [per].

You do not need this chat again. To change what you are looking for, tell me in
any chat: update my top picks."

Use the number in `data.volume.daily_cap` if the person changed it.

Then, only if something in the environment affects them, one line and no more:
the checks are billed to `ANTHROPIC_API_KEY` rather than their plan, or the
chat that runs them sits in the wrong folder or on a weaker model. One line
for all of it, at the end, where it cannot interrupt the part they came for.
Nothing else about folders, models, keys or scheduled tasks reaches them.

## When things are not standard

| Situation | Do |
|---|---|
| Only an old CV | Take it, then ask what has changed since |
| A CV and a LinkedIn export | Take both; the newer fact wins; ask when they disagree on something that matters |
| Will not share pay | Skip it, use the pay floor if there is one, add no pay rule |
| "Just the highest pay at the biggest names" | Respect it; ask once for hard rules; build the brief as stated |
| Wants many roles | Set the ceiling they ask for, up to 100 in one period; nothing rations it. Where their rules leave fewer than that, say so as a fact. The Radar shows every role that passes their filters, picks or not |
| "Only if extraordinary" | A low ceiling, a few a month; record that a role must beat the current one on at least two things that matter |
| Answers that conflict | Raise it right after the answer that causes it, as "Ask when unsure" says |
| Asks you to apply or write to a recruiter | Not part of this |
| A command exits 3 | Ask the person to open RoleBand |
| A command exits 4 | Name the setting in `error.details`; do not work around it |
| Setup moved from another assistant | Carry on from `next_step`; before creating a task, ask whether this assistant should now run the checks |

## Changing things later

1. `roleband brief get --json`.
2. Make the change the person asked for with `roleband brief patch`, sending
   `target: "active"`: a change of the active brief is a new version. In a
   chat with the person you may change anything, hard rules included, in the
   forms "Save answers in forms RoleBand reads" names.
3. Show only what changed, as "Show what an answer became" says.
4. Run `roleband picks preflight --json` and raise what the change brought up,
   as the final check says.
5. Ask: "Want me to run this over everything open now?" If yes, run the
   routine once.

**Where top picks looks.** When the person wants it to look wider or narrower
(levels, places, kinds of role, work modes), read it with
`roleband picks scope get --json`, show the change as a dry run with its count,
and send it only after their yes, as "Changing where top picks looks" (under
`confirm`) says. The Board stays as they set it.

**How many picks they want.** The ceiling is theirs and changes whenever they
ask, in either direction, up to a hundred in one period:
`echo '{"budget": {"count": 10, "per": "day"}, "target": "active", "reason": "They asked for more"}' | roleband brief patch --input - --if-revision N --expected-workspace WORKSPACE --idempotency-key KEY --json`.
Someone who says they are hearing too little, or who has started looking in
earnest, is asking for this. Raising it never lowers the bar: it only stops
good roles waiting behind a ceiling.

**The daily limit.** This is the reading limit, not the picks. You read at most
1,000 roles a day unless the person changes it, from 1 to 5,000. When they ask,
change it:
`roleband picks switch --daily-cap 300 --expected-workspace WORKSPACE --idempotency-key KEY --json`. A lower
limit uses less of their plan; the roles over it wait for the next day.

**Why a role was or was not picked.** `roleband picks list --json` lists the
picks that stand with their reasons; `--view near_misses` and `--view passed`
list the others. `--view removed` lists the picks the person marked Not for
me, each with why in `reaction.reason` and their own words in
`reaction.reason_text`.

To start over, begin a new draft from the reading: send `target: "draft"`.
The old versions are kept.
