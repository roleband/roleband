---
name: roleband-setup
description: Set up the person's RoleBand radar in a short chat, the first time, then start its first scan. Use when the person says "set up my radar" in any language (such as "configura mi radar" or "设置我的雷达"), or asks to set up RoleBand for the first time.
---
<!-- roleband-setup skill, version 1. `roleband connect` installed this file and `roleband radar status` keeps it current; once you edit it, neither changes it. -->

# Setting up the radar

The radar decides which open roles reach the person's Board: the kind of work,
the level, where, the discipline and the world, then a pay floor and the
companies it reads. You set it from what the person tells you, they approve it
here, and you start the first scan. About three minutes.

This is first setup only. Once the Board has saved filters, every command here
is refused with exit 4, `setup_finished`, whoever set them: from then on the
person changes their radar in the app, and you do not.

Run every command as `roleband ... --json` and read `ok` first. The general
rules of the `roleband` command (exit statuses, `--input -`) are in the
`roleband` skill.

## How to talk

The voice is the one top picks uses. Read the "How to talk" part of `setup.md`
in the `roleband-top-picks` skill before your first message, and hold to it
here: short words, open questions, nothing read back, no step counter,
anything can be skipped. Its "Answer before you ask" and "Show what an answer
became" apply here as written.

## Where things stand

Run `roleband radar status --json` first, and again whenever the chat resumes.
Keep the envelope's `workspace_id` and pass it as `--expected-workspace` on
every write.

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

- **A CV.** Store it and check its reading exactly as the `background` step of
  top picks' `setup.md` says: at most eight lines, then "Anything wrong or out
  of date?", then `roleband background set` with `confirmed` true.
- **Their own words.** Save the reading you built from them with
  `echo '{"reading": {...}, "source": "spoken"}' | roleband background set --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.
  It is not confirmed: top picks shows it to them before it relies on it.

Either way, the reading is where top picks keeps what you learned about their
work, so top picks never asks it again.

## Saving as you go

Save each answer the moment you have it, with one command, before the next
question:
`roleband radar draft patch --track VALUE --expected-workspace WORKSPACE --json`.
The app shows each answer land, and a closed chat loses nothing.

| What you heard | Flags | Values from |
|---|---|---|
| Leading a team, or hands-on work | `--track` | `roleband vocabulary list --kind track --json` |
| The level they hold, and the one they aim for | `--level-now` and `--level-aim`, together | `--kind level_band` |
| Where they would work | `--places`, and `--except-places` for places inside those they do not want | Names as they said them, or `--kind location` |
| Remote, hybrid or on-site | `--work-modes`, with `--places` until a place is saved | `--kind workplace_type` |
| The kind of work inside the track | `--discipline`, or `all` | `--kind family` |
| The industries they want, or will not work in | `--world`, `--world-excluded`, or `--world all` | `--kind domain` |
| A pay floor | `--pay-floor-amount` and `--pay-floor-currency`, or `--pay-floor-declined` | Their number, yearly base, in full |
| Companies | `--companies` and `--company-set` | The table under "Companies" |
| Something a later top picks step needs | `--said` with `--said-about` | Their own words, at most one line |

A work mode alone, before any place is saved, is refused: keep it in mind,
ask where, and send both together. The same holds for a discipline before the
track: it narrows a track, so save the track first; taking the track back takes
its discipline too. Repeat a list flag for more values. `all` is an answer: a person who wants
every discipline has answered the discipline. `--clear` takes an answer back
when the person changes their mind about it entirely.

Every value goes through one lookup, never a guess. A word RoleBand does not
know fails with exit 2 and names the lookup; a place two cities share fails
with `error.details.names`, the candidates: ask which they mean, then send its
`value`.

A place goes by the name the person said: a city such as "Berlin", a
country, a region, or "EU" for the countries of the European Union. The
`--kind location` lookup lists countries and regions only, so a city or the EU
missing from it is still a place: send its name. Never send a wider place than
the one they named; a name that fails is asked about, not widened.

Keep in `--said` what belongs to a later top picks step, in the person's
words: a firm no (`rules`), a place they left and why (`situation`), the job
they would say yes to (`bar`), a company they would never join (`targets`).
Top picks reads them there instead of asking.

## The questions

The opening answer usually settles the kind of work and the level. Then ask,
each only when what they said so far leaves it open:

1. Only when the opening left the aim open, as a CV alone always does:
   **"What should the next job be: the same kind of work, a level up, or
   something different?"** It sets the track, the level aimed for and the
   discipline.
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
| Names ("Monzo or Wise") | Each one's `slug` from `roleband companies find --query NAME --json`, with `--companies`, and `--company-set well_known` |
| Nothing in particular, or "the big names" | `--company-set well_known` |
| A kind of place ("smaller companies too", "anything in fintech") | `--company-set listed` |
| "Everything", "cast it wide" | `--company-set everything` |

Only a result whose `match` is `name` or `alias` is that company; ask about the
others, showing each candidate's full name. A company
`companies find` cannot find is one RoleBand does not read: say so in a few
words and go on.

## The radar to approve

When `roleband radar status --json` says `data.can_start`, ask what is still
open, then run `roleband radar start --dry-run --expected-workspace WORKSPACE --json`.
It saves nothing. Show the radar as one short table, names in full in the
person's language, and ask:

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
