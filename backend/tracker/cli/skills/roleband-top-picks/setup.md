# Setting up top picks

About ten minutes. `roleband picks status --json` names the next step in
`data.setup.next_step`. Do that step, save, then read the status again. Never
skip ahead, and never redo a step the status says is done unless the person
asks.

## How to talk

Three ideas run through setup:

1. **Ask like a talent advisor.** The questions that shape the brief are open.
   The person answers in their own words, at any length, and you listen for
   what they did not say outright.
2. **Never repeat; say only what is new to them.** The person knows what they
   said. Tell them what their words became when it has consequences, and raise
   problems while they can still be fixed.
3. **Show information so it can be scanned.** What you present (cards,
   problems, results) is short, structured and the same every time.

### Always

- Speak the person's language, in every line you write: questions, the
  progress line, the labels and the templates below.
- Never ask what `data.known`, the reading or the brief already answers.
- Anything can be skipped. Say in a few words why you ask about pay, and accept
  "skip" without comment.
- If the person says it is enough, stop asking, go to `confirm`, and list what
  is missing under `gaps`.
- Save at the end of every step. An interruption must lose nothing.

### Open questions are the default

The questions that shape the brief are open. Never turn them into a choice
list, never offer quick answers for them, and never answer them for the
person.

| Step | Open questions |
|---|---|
| `background` | Tell me about your work, in your own words |
| `situation` | What must a new role not take away? What is missing now? |
| `bar` | The role that would make you update your CV tonight; the one you would turn down |
| `rules` | What rules a role out, whatever else it offers? |
| `targets` | Who would you take a call from? Who would you never join? |
| `calibration` | What decides it, for this role? |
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
how actively they are looking, visa sponsorship, how often they want to hear,
yes, no or close on a calibration card (always followed by "What decides
it?"), the go-ahead to try the brief, and a change you propose. `tradeoffs` is
the one step built on choices: each question there is an either/or. Hosts that
show buttons may add them for these, and only for these.

### No say-back

When an answer is clear, the next question builds on it. That is how the
person knows they were heard. Do not restate their answer, do not summarize
it, and do not open with "So you…" or "What I hear is…". The one exception is
the reading of their background, which they must check: show it as
`background` says.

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
🔒 [Kind of work] is a hard no: those roles will not reach you.
🔒 Never below senior, and senior only with a base of [full amount] or more.
🚫 [Full company name] and [full company name]: I will pass on every role there.
```

Not: "You said you don't want to work in [kind of work]."

### Ask when unsure, as it happens

Raise it right after the answer that causes it; do not save it for the end.

- **A conflict with an earlier answer.** Put both side by side in their words
  and ask which wins, and when. Save the answer as a trade-off.
- **A preference that sounds like a hard no**, or a hard no that sounds soft:
  "Is that a hard no, or could the right role change your mind?"
- **A guess you had to make.** Ask it as a question, never state it as a fact.

### A chat that resumes

A chat that picks up setup from another one has only what RoleBand stored.
Quote the person only with words stored in the brief (a rule's `text`, a pull,
a trade-off) or the reading. Never rebuild a quote from memory, and never ask
again what is stored.

## Presenting

### Keep each message light

- One question per message. Put it last, in **bold**, on its own line.
- Before it, only what the person needs to answer it: a line on what an
  answer became, a card, an issue, or a table. No preamble, no recap of
  earlier steps.
- Prefer a short list or table over a paragraph whenever you show more than
  two facts. Keep paragraphs to three sentences.

### Progress line

The first message of a step opens with it, in italics. Later messages of the
same step leave it out.

```
_Step [number] of 11 · [step name]_
```

| # | Step | Shown as |
|---|---|---|
| 1 | `background` | Your background |
| 2 | `situation` | Where you stand |
| 3 | `bar` | Your ideal role |
| 4 | `rules` | Hard rules |
| 5 | `tradeoffs` | Trade-offs |
| 6 | `targets` | Companies |
| 7 | `calibration` | Calibration |
| 8 | `budget` | How often |
| 9 | `confirm` | Final check |
| 10 | `trial` | Trial on today's roles |
| 11 | `routine` | Regular checks |

A skipped or deferred step keeps its number; say "skipped" in the line.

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
```

- Stated pay and estimates on one line, each labeled.
- Unknown facts say "not stated"; never leave a field out silently.
- One line on the job; no more.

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
| How often | Up to [number] a month |
```

## Saving the brief

The steps from `situation` to `budget` each save their part of the brief with
one command:
`echo '{"urgency": "open", "baseline": {...}, "reason": "Where they stand today"}' | roleband brief patch --input - --if-revision N --idempotency-key KEY --json`.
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

Say what will happen (a few questions, then a trial on roles open today), that
it takes about ten minutes, that everything is kept in RoleBand on this
computer, and that any question can be skipped. Then ask:

"To start, drop your CV here as a file. A PDF or Word document works, and so
does a LinkedIn profile saved as a PDF. No CV to hand? Tell me about your work
in your own words instead, for as long as you like."

## `background`

Three ways in, one result: a reading the person has confirmed.

**A file.** Store it: `roleband background add-document --file PATH --idempotency-key KEY --json`,
and keep `data.document.id`. Read it yourself. Convert a Word file to text
first (on a Mac: `textutil -convert txt FILE`). For a Pages file, ask for a PDF
export. If a PDF is a scan you cannot read, say so and ask for another file or
their own words. Say once that the CV is read by this assistant's model, as
the roles are.

**Their own words.** Invite a long answer and do not interrupt: "Tell me what
you do now, what you did before, and what you are good at. Dictation is fine."
Then ask only for what is still missing, four questions at most: current title
and level, years of experience, the skills they are hired for, where they are
based.

**The minimum.** If they want neither, ask three things: current title, years
of experience, field. Say once: "Picks will follow what you want more than what
you have done, so I may be less sure a role is within reach."

Build the reading: `current`, `history` (up to six), `years`, `strengths` (up
to eight), `scope`, `places`, `education`, `languages`, `gaps`.

Show it in at most eight lines and ask: "Is anything here wrong or out of
date?" Apply corrections, then save:
`echo '{"reading": {...}, "source": "document", "document_id": 12, "confirmed": true}' | roleband background set --input - --idempotency-key KEY --json`.
`source` is `document`, `spoken` or `minimal`; `document_id` goes only with a
stored file. Only send `confirmed: true` after the person agreed.

## `situation`

1. "Which is closest to you right now: happy where I am, open to the right
   thing, actively looking, or between roles?"
2. "What is good about your current role, the things a new one must not lose?"
3. "What is missing, the thing that would make you listen?"
4. "So that I can tell a step up from a step sideways: roughly what is your
   total pay now, or the number a new role would have to beat? Skip this if you
   prefer." If `data.known.pay_floor` is set, offer it instead of asking cold.
5. "Where do you need to be? Fully remote, hybrid in a city, open to moving?"
6. Only where it applies: "Do you need an employer to sponsor a work permit?"

Save `urgency` (`not_looking`, `open`, `active` or `between_roles`) and
`baseline` (`title`, `level`, `employer`, `pay`, `currency`, `place`,
`work_mode`, and what they must keep and what is missing in `keep` and
`missing`).

## `bar`

1. "Describe one role that would make you update your CV tonight."
2. One probe: "What about it matters most: the level, the problem, the company,
   the pay, the people?"
3. "Now the opposite: a role that looks perfect on paper that you would still
   turn down. What is wrong with it?"

Save each as one of the `pulls`, with a `weight` from 1 to 3 and
`source: stated`.

## `rules`

1. "What is a hard no? Things that rule a role out whatever else it offers."
2. For each: "Is that a hard no, or would the right role change your mind?"
   Only a firm answer becomes a rule. The rest become pulls of weight 3.
3. "Any of these also a hard no: relocation, travel above some share, on-call,
   a level below your current one, contract work, a particular industry?"
4. "Should roles at your current employer be left out?"

Save each rule with the person's words in `text` and, when one fits, a
checkable form in `check`: `min_base`, `min_total`, `places`, `work_modes`,
`min_level` or `avoid_companies`. RoleBand applies those itself. A rule no form
fits has `check: null`, and you judge it by reading each posting.

A level taken only on a condition is two rules. For "director and above;
senior only with a base above [amount]":
`echo '{"rules": [{"text": "Never below senior", "check": {"form": "min_level", "level": "senior"}}, {"text": "Senior roles only with a base of AMOUNT or more", "check": null}], "reason": "Hard rules"}' | roleband brief patch --input - --if-revision N --idempotency-key KEY --json`,
with the amount written in full in place of `AMOUNT`.

5. Check the volume. Read `roleband picks status --json` again and say the
   number in `data.volume.expected_per_day`: "These rules leave about
   [number] new roles a day for me to read." If it is above
   `data.volume.daily_cap`, the person's daily limit, ask for one more rule,
   starting with the kind `data.volume.by_rule` shows removes most, such as a
   minimum level. Repeat until a normal day fits.
6. Run `roleband picks preflight --json` and raise, right away, any
   `filter_excludes_wanted`, `rule_conflicts_scope` or `rule_could_be_checked`
   issue, as the final check says (under `confirm`). Leave the others for
   `targets` and `confirm`. Doing this now puts a filter problem in front of
   the person before calibration draws its cards from the filtered roles.

## `tradeoffs`

Three to five forced choices, only on tensions their answers left open:

- "Same pay as now with a step up in scope, or 30% more pay for the job you
  already do. Which one gets your attention?"
- "A well-known company where you own a small part, or a company few have heard
  of where you own the whole thing?"
- "A higher salary with little equity, or a lower salary with equity that might
  be worth a lot?"
- "Lead a team, or stay hands-on at a higher level?"
- "A problem you care about at today's pay, or a dull one for much more?"
- "The level you want with three days in an office, or one level lower fully
  remote?"

Save each in `tradeoffs` as a statement of what wins.

## `targets`

1. "Which companies would you take a call from without thinking? Names, or
   kinds of company."
2. "Any you would never join?"
3. If their answers point away from their history: "Is a change of direction
   the point, and how far a stretch should I allow?"

Look up every company they name: `roleband companies find --query NAME --json`.
Only a result whose `match` is `name` or `alias` is that company; ask about the
others, showing each candidate's full name. Show the names you matched in full,
so a misheard one is caught.

Save `targets` (`companies`, `kinds`, `avoid`) and, for a change of direction,
`direction`. `kinds` holds every kind of role they said they would take, at
this step or an earlier one, spelled as RoleBand spells it (see "Save answers
in forms RoleBand reads"). For a person who said engineering management is
fine too:
`echo '{"targets": {"companies": ["COMPANY"], "kinds": ["Engineering Management"], "avoid": []}, "reason": "Companies"}' | roleband brief patch --input - --if-revision N --idempotency-key KEY --json`.

Then run `roleband picks preflight --json` and raise, right away, any
`filter_excludes_wanted`, `target_not_followed`, `target_unresolved` or
`avoid_unresolved` issue, as the final check says. For a company they do not
follow yet, offer to follow it so RoleBand reads its roles, and on a yes follow
it yourself: `roleband companies follow SLUG --json`, with the slug the issue
names in `company`. When that stops with `approval_required`, show them
`error.details.agreement` word for word and send it back as `agreement` only
after they agree. A company that is not `followable` cannot be read: say so
once.

## `calibration`

Skip this step when `data.setup.deferred` lists it (no roles yet).

Before the first card, say, in these words or close to them: "I'll show you a
few real roles. Some are chosen to test where your limits are, so expect a few
you'd never take. Your 'no' and why teach me as much as your 'yes'."

`roleband picks samples --json` returns about eight postings. Show one at a
time as a role card, with "Card [n] of [total]" above the title, and ask:
**Would this get your attention? Yes, no, or close. What decides it?** Six to
eight answers are enough; stop early when they stop adding anything. Save each
in `examples` with the `job`, the `reaction` (`wanted`, `unwanted` or `close`)
and their `reason`, and add any pull or rule it reveals with
`source: reaction`.

## `budget`

"How often do you want to hear from me? A few roles a month is what I suggest.
About one a week and more often are the other choices." Save `budget` as 3, 5
or 10 picks a month.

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
| `low_volume` | `open_roles` now and `new_per_week` fall short of the `needed` roles for their budget; `removes_most` names the filter or rule that removes the most | Say the numbers and ask whether that is the trade they want |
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
`echo '{"if_revision": N, "add_levels": ["senior", "staff"], "dry_run": true}' | roleband picks scope patch --input - --idempotency-key KEY --json`.
The answer saves nothing and says how many more open roles the change lets
through (`more_open_roles`). Show the filter against what they said, and the
count:

```
**[n]. ⚠️ Top picks leaves out roles you would take**

| Top picks looks at | What you told me |
|---|---|
| Levels: [levels] | [their words, as stored in the brief] |

Adding [values] lets through [more_open_roles] more open roles today.

**Shall I add [values]?**
```

On their yes, and only then, send the same change without `dry_run`, under a
new key:
`echo '{"if_revision": N, "add_levels": ["senior", "staff"]}' | roleband picks scope patch --input - --idempotency-key KEY --json`.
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

**When a role does both, which should win?**
```

The volume:

```
**[n]. Few roles will qualify**
- Your rules leave [open_roles] open roles today and about [new_per_week] new ones a week for me to read.
- You asked for up to [budget] picks a month.
- What removes the most: [the filter or rule removes_most names].

**Is that the trade you want, or should that bend for some roles?**
```

### When nothing is wrong

One line: "Nothing in your answers pulls against each other, and top picks
looks where you described."

### The go-ahead

Then the one simple question: **Ready to try this on the roles open today?**
If the person asks to see the whole brief, show it as "The brief, on request"
says. Then save and activate, with a `summary` of the brief in a few lines
(not shown as a read-back):
`echo '{"summary": "...", "reason": "Setup"}' | roleband brief patch --input - --activate --if-revision N --idempotency-key KEY --json`.

## `trial`

Skip when deferred. Before the trial, say, in these words or close to them:
"The trial results show here in the chat only. Real picks appear in Top picks
in RoleBand after the regular checks start, at the next step."

Read `judging.md`. Open a trial run:
`roleband picks begin --trial --model YOUR_MODEL_NAME --idempotency-key KEY --json`.
It hands up to 30 open roles. Judge them, send the verdicts, finish the run.

Show the results:

```
⭐ [n] picks · ◐ [n] near misses · ✕ [n] passed, out of [n] roles open today.
```

- At most five picks, each as a role card with its reasons as two to four
  bullets.
- Up to three near misses, if there are any, each as one line naming the one
  thing that failed.

Then ask:

1. "Which of these would you not have wanted to hear about?"
2. "Is a role missing that you already know about and would have wanted?"

Change the brief from the answers and run the trial once more only if something
changed. If nothing qualifies, say: "Nothing open today clears your bar. That is
normal, and it is what this is for."

## `routine`

1. A scheduled task keeps the folder and the model of the chat that creates it.
   Before creating it, check two things and tell the person if either is off:
   this chat is not inside a project folder (their home folder is right), and
   the model selected is this app's strongest.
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
   `roleband picks switch --state on --routine-host claude-code --schedule "daily 09:30 and 17:30" --idempotency-key KEY --json`.
4. Run the routine once now, for real. It must end with a finished run. Setup
   is not complete until `picks status` shows that run.
5. In Claude Code, check whether `ANTHROPIC_API_KEY` is set in the environment.
   If it is, tell the person that checks would be billed to that key and not to
   their plan.

## `done`

Say:

"You are set. I check after RoleBand scans, a couple of times a day. The first
checks read the roles already open, best fit first, up to 1,000 a day. When a
role clears your bar it is waiting in Top picks in RoleBand, with my reasons.

You do not need this chat again. To change what you are looking for, tell me in
any chat: update my top picks."

Use the number in `data.volume.daily_cap` if the person changed it.

## When things are not standard

| Situation | Do |
|---|---|
| Only an old CV | Take it, then ask what has changed since |
| A CV and a LinkedIn export | Take both; the newer fact wins; ask when they disagree on something that matters |
| Will not share pay | Skip it, use the pay floor if there is one, add no pay rule |
| "Just the highest pay at the biggest names" | Respect it; ask once for hard rules; build the brief as stated |
| Wants many roles | Say this shows few on purpose; set the highest budget; point to the Radar's full view |
| "Only if extraordinary" | Lowest budget; record that a role must beat the current one on at least two things that matter |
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
5. Ask: "Shall I look again at the roles open now with this?" If yes, run the
   routine once.

**Where top picks looks.** When the person wants it to look wider or narrower
(levels, places, kinds of role, work modes), read it with
`roleband picks scope get --json`, show the change as a dry run with its count,
and send it only after their yes, as "Changing where top picks looks" (under
`confirm`) says. The Board stays as they set it.

**The daily limit.** You read at most 1,000 roles a day unless the person
changes it, from 1 to 5,000. When they ask, change it:
`roleband picks switch --daily-cap 300 --idempotency-key KEY --json`. A lower
limit uses less of their plan; the roles over it wait for the next day.

**Why a role was or was not picked.** `roleband picks list --json` lists the
picks that stand with their reasons; `--view near_misses` and `--view passed`
list the others. `--view removed` lists the picks the person marked Not for
me, each with why in `reaction.reason` and their own words in
`reaction.reason_text`.

To start over, begin a new draft from the reading: send `target: "draft"`.
The old versions are kept.
