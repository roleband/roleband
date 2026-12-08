---
name: roleband-setup
description: Set up the person's RoleBand radar in a short chat, the first time, then start its first scan. Use when the person says "set up my radar" in any language (such as "configura mi radar" or "设置我的雷达"), or asks to set up RoleBand for the first time.
---
<!-- roleband-setup skill, version 2. `roleband connect` installed this file and `roleband radar status` keeps it current; once you edit it, neither changes it. -->

# Setting up the radar

The radar decides which open roles reach the person's Board: the kind of work,
the level, where, the discipline and the world, then a pay floor and the
companies it reads. You set it from what the person tells you, they approve it
here, and you start the first scan. About three minutes.

This is first setup only. Once the Board has saved filters, every command here
is refused with exit 4, `setup_finished`, whoever set them: from then on the
person changes their radar in the app, and you do not.

## One call a turn

The person waits through every call you make, and nothing in RoleBand helps you
ask the next question. This file holds every command, flag and value first
setup needs, so:

- Read nothing else first: not the `roleband` skill, not the
  `roleband-top-picks` files, no `capabilities`, no `describe`.
- Before your first message, run `roleband radar status --json` and nothing
  else.
- After each answer, run one `roleband radar draft patch` carrying every answer
  that message gave. Its answer is the status (`data.can_start`, `data.next`,
  `data.saved`), so never run `radar status` after it.
- Send values from the lists below, and companies and places by the names the
  person said. Never look one up before saving: a refusal says exactly what to
  fix.
- Two calls that do not depend on each other, such as `background set` and the
  patch after the opening answer, go side by side in one step where your host
  allows it.

Only the turn that saves the last answer the radar needs makes a second call,
the dry run, after the patch.

Run every command as `roleband ... --json` and read `ok` first, then `data`, or
`error.code`, `error.message` and `error.details`. Where `roleband` is a tool
rather than a shell command, call the tool named `roleband` with the words
after `roleband` as its arguments, one each. `WORKSPACE` below is the
`workspace_id` of the first answer's envelope. `KEY` is a token of your own for
that one change, such as setup-start-1; when a call answers nothing, or
answers exit 3 or 8 saying it can be retried, run it once more with the same
key.

## How to talk

Each message is the next question. Add to it only what the person needs.

- **Never read their answer back.** No "Saved", no "So you want", no summary of
  what they said or of what you stored. They know what they said, and the
  radar at the end shows every answer once: that is where they check it.
- **A line before the question only when it is news to them:** a company
  RoleBand cannot read, a name that fits two places or two companies, an answer
  that could not be saved. One line.
- **Work answers out instead of asking.** Turn what they said into every answer
  it settles, and save each. "A senior product manager who wants to lead a big
  team" is `management`, `senior` today, aiming for `director_plus`. Ask only
  what you cannot reasonably work out: a wrong reading is caught at the end.
- **Ask only about what the radar keeps:** the seven answers below. Never the
  size of a team, how many people they lead, their employer or their years.
  Never ask about one answer twice, in other words either.
- **Short words, short questions,** open, in the person's language. No filler,
  no praise, no step numbers and no progress counts. Anything can be skipped.
- **One topic per message,** the question last, in bold.
- **Never mention this file,** its rules, or the commands you run. The person
  sees questions, and at the end their radar.

## Where things stand

Run `roleband radar status --json` first, and again whenever the chat resumes.

| `data.state` | Do |
|---|---|
| `open` | Start at the opening, below |
| `under_way` or `ready` | Carry on: ask only what `data.next` and the rest of `data.saved` leave open. Never ask again what is saved |
| `finished` | Setup is over. Say so in one line, and offer top picks as "After the yes" says |

`data.said` holds what the person already said in passing. Never ask it again.

## The opening

Say what will happen and ask, in one message:

"I will set up your radar. A few questions, about three minutes. Skip anything
you like. Your answers are saved on this computer, and what you say here goes
to the AI model behind this chat.

**What kind of work do you do, and what should the next job be? Say it any way
you like, and take as long as you like. If you happen to have a CV to hand you
can drop it in, and I will read that instead.**"

The CV is a shortcut offered in passing, never a request.

Either way you build a reading of their work: `current`, `history` (up to six),
`years`, `strengths` (up to eight), `scope`, `places`, `education`,
`languages`, `gaps`, leaving out what you do not know. Top picks keeps it, so
it never asks about their work again.

- **Their own words.** Save the reading and the answers they settle side by
  side, without showing either:
  `echo '{"reading": {...}, "source": "spoken"}' | roleband background set --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.
  It is not confirmed: top picks shows it to them before it relies on it.
- **A CV.** Store it with
  `roleband background add-document --file PATH --expected-workspace WORKSPACE --idempotency-key KEY --json`,
  read it yourself (convert a Word file to text first), and save the answers it
  settles. Show the reading in at most eight lines and ask "Anything wrong or
  out of date?" This reading is the one thing they check in full. Then save it
  with the corrections, `"source": "document"`, the stored file's
  `document_id` and `"confirmed": true`.

## Saving as you go

Save each answer the moment you have it, before the next question, with one
command for everything the message gave:
`roleband radar draft patch --track VALUE --level-now VALUE --level-aim VALUE --expected-workspace WORKSPACE --json`.
The app shows each answer land, and a closed chat loses nothing.

| What you heard | Flags | Values |
|---|---|---|
| Leading people, or hands-on work | `--track` | Tracks, below, or `all` |
| The level they hold, and the one they aim for | `--level-now` and `--level-aim`, together | Levels, below |
| Where they would work | `--places`, and `--except-places` for places inside those they do not want | Names as they said them |
| Remote, hybrid or on-site | `--work-modes`, with `--places` until a place is saved | `remote`, `hybrid`, `onsite`, or `all` |
| The kind of work inside the track | `--discipline`, or `all` | Disciplines, below |
| The industries they want, or will not work in | `--world`, `--world-excluded`, or `--world all` | Industries, below |
| A pay floor | `--pay-floor-amount` and `--pay-floor-currency`, or `--pay-floor-declined` | Their number, yearly base, in full; a three-letter currency |
| Companies | `--companies` and `--company-set` | Names as they said them, and the set under "Companies" |
| Something a later top picks step needs | `--said` with `--said-about` | Their own words, at most one line |

**Tracks.** `management`: leading people, at any level and in any discipline.
`product_program`: product and program roles. `technical`: hands-on
engineering, research, data, design and other specialist work.
`business_customer`: hands-on sales, marketing, customer, operations, finance,
people and legal work.

**Levels**, lowest first: `intern`, `entry`, `mid`, `senior`, `staff`,
`principal`, `director_plus` (director, head of, VP and above). The aim is the
level they hold when they want no step up.

**Disciplines.** `engineering_management`, `product_management`,
`technical_program_management`, `program_management`, `ml_ai_research`,
`data_science`, `data_engineering`, `security_engineering`,
`infrastructure_sre`, `hardware_engineering`, `software_engineering`,
`design_ux`, `developer_relations`, `solutions_sales_eng`,
`technical_writing`, `it_support`, `sales_business_development`,
`customer_success`, `marketing_communications`,
`business_operations_strategy`, `operations_facilities`,
`finance_accounting`, `people_recruiting`, `legal_policy`. The discipline is
never its own question: save the ones they named, or `all`.

**Industries.** `ai_ml`, `cloud_infra`, `data_analytics`,
`developer_platform`, `security_privacy`, `devices_hardware`,
`payments_fintech`, `finance_accounting`, `health_bio`,
`media_entertainment`, `advertising`, `marketing_brand`, `retail_commerce`,
`logistics_fulfillment`, `public_sector`, `people_workplace`,
`customer_support`, `corporate_operations`, `facilities_realestate`.

Repeat a list flag for more values. `all` is an answer: a person who wants
every discipline has answered the discipline. `--clear` takes an answer back
when the person changes their mind about it entirely.

A work mode alone, before any place is saved, is refused: keep it in mind,
ask where, and send both together. The same holds for a discipline before the
track: it narrows a track, so save the track first; taking the track back takes
its discipline too.

A place goes by the name the person said: a city such as "Berlin", a
country, a region, or "EU" for the countries of the European Union. Never
send a wider place than the one they named; a name that fails is asked about,
not widened.

A value RoleBand does not know refuses the whole patch with exit 2 and saves
nothing: send it again with the value fixed from the lists above. A place two
cities share fails with `error.details.names`, the candidates: ask which they
mean, then send its `value`. A place name that fails outright is asked about;
`roleband vocabulary list --kind location --contains WORDS --json` lists the
countries and regions RoleBand knows by that name.

Keep in `--said` what belongs to a later top picks step, in the person's
words: a firm no (`rules`), a place they left and why (`situation`), the job
they would say yes to (`bar`), a company they would never join (`targets`).
Top picks reads them there instead of asking.

## The questions

The opening answer usually settles the kind of work and the level, and often
more. Then ask, each only when what they said so far leaves it open, and
nothing else:

1. Only when the opening left the level or the aim open, as a CV alone always
   leaves the aim: **"What should the next job be: the same kind of work, a
   level up, or something different?"** Where you cannot tell the level they
   hold, ask their title now as the first half.
2. Whatever the answers so far left open about where:
   **"Would you move for the right job? And does it have to be remote, or are
   some days in an office fine?"** Where you do not know where they are based,
   ask that as the first half.
3. Once: "To keep out jobs that pay too little I need a number. Roughly what do
   you earn now, or what would a new job have to beat? Skip it if you would
   rather not." A skip is saved as `--pay-floor-declined`, without comment.
4. Only when nothing said so far names a company or a kind of place:
   **"Any companies you already have your eye on? Names, or just the kind of
   place."**

The world is rarely worth its own question. Save `--world all` unless they
named industries they want or will not touch.

A skip is fine, and never a guess. The radar starts only once it knows the kind
of work, the level and where (`data.can_start`). When one of those is skipped,
say in one line that the scan can start once you have it, here whenever they
like or in the app by hand, and go on with the rest.

## Companies

Use what you heard. Never ask them to choose between sets.

| The person said | Save |
|---|---|
| Names ("Monzo or Wise") | The names as they said them with `--companies`, and `--company-set well_known` |
| Nothing in particular, or "the big names" | `--company-set well_known` |
| A kind of place ("smaller companies too", "anything in fintech") | `--company-set listed` |
| "Everything", "cast it wide" | `--company-set everything` |

The patch finds each company by its own name or a name it goes by. A name that
fits no company, or several, refuses the patch and saves nothing;
`error.details.candidates` lists, for each such name, the companies it could
be. Save the rest again without it, and ask which they meant, showing each
candidate's full name; then send its `slug` with every slug already in
`data.draft.companies.named`, since `--companies` replaces that list. A name with no candidates is a
company RoleBand does not read: say so in a few words and go on. When the
refusal has no `candidates` at all, the person keeps company names from
assistants: ask for the company's full name instead.

## The radar to approve

When the patch, or the status of a chat that resumes, answers
`data.can_start` true and nothing you would still ask is open, run `roleband radar start --dry-run --expected-workspace WORKSPACE --json`
in the same turn. It saves nothing. Show the radar as one short table, names
in full in the person's language, and ask:

```
**Your radar**

| | |
|---|---|
| Kind of work | [Track] · [Discipline] |
| Level | [Level now] today, up to [level aimed for] |
| 📍 Where | [Place] · [Place], not [Place] |
| Industries | [Industry] · [Industry], not [Industry] |
| 💵 Pay floor | [Full amount] base or more |
| Companies | [Number] well-known companies, plus [Company] and [Company] |

**Shall I start the scan?**
```

- A row with no answer says "Any". "Not" names each place in
  `data.draft.places.exclude` and each industry in `data.draft.world.exclude`;
  leave it out when there are none.
- The Companies line is what you understood, so a wrong reading is caught now.
  The number is `data.following` of the dry run; name each company of
  `data.named`, and say "every listed company" or "every company RoleBand can
  read" for the wider sets.
- Each text in `data.agreements` goes under the table word for word, as
  written. The person's yes to the scan is their yes to those texts too, and
  only then.

A correction is saved with `radar draft patch` and shown again as a table.

## Starting

After a clear yes, and only then:
`roleband radar start --if-revision REVISION --agreements TEXT --expected-workspace WORKSPACE --idempotency-key KEY --json`,
with the dry run's `data.revision`, the radar they said yes to, and one
`--agreements` for each text of the dry run, exactly as shown. Keep the key for
a retry.

| Exit | Code | Do |
|---|---|---|
| 0 | | The radar is set and the first scan is running |
| 2 | `invalid_input` | `error.details.missing` names answers still to give; `unexpected` an agreement to read again with a dry run |
| 4 | `setup_finished` | The radar was set in the meantime, in the app or another chat. Say so, and go to the offer |
| 6 | `revision_conflict` | The answers changed after the table was shown, in another chat. Run the dry run again, show the new table, and start only after a yes to it |
| 7 | `approval_required` | Show `error.details.agreements` word for word, and start again only after their yes |

Never send an agreement the person did not see, and never agree for them.

## After the yes

Say what happened in one line, using `data.following`: "Your radar is scanning
[number] companies. The first roles reach your Board in a few minutes."

Then offer top picks in the same message:

"**Want only the best roles, not the whole list?** Tell me what a great job
looks like for you, and I will read every new role and show you the few that
fit."

The offer says what they get and nothing else: no time it takes, no list of
what you already know.

- On yes, go on with the `roleband-top-picks` skill: `roleband picks status --json`,
  then its `setup.md` from `data.setup.next_step`. It reads what you saved here
  and asks none of it again.
- On "not now", end in one line: "You are set. When you want me to pick roles
  for you, say in any chat: set up my top picks."

## When something is not standard

- **Exit 3.** RoleBand is not running: ask the person to open the app, then
  read `radar status` again.
- **Exit 4 with `writes_disabled`.** Changes are off in Settings, under the
  assistant's access, or following companies is (`error.details.group`
  `controlling_collection`): say which and where, in one line, and wait.
- **A scheduled task.** Never run this skill in one. First setup needs the
  person, and every write is refused there.
