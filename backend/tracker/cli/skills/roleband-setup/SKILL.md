---
name: roleband-setup
description: Set up the person's RoleBand radar in a short chat, the first time, then start its first scan. Use when the person says "set up my radar" in any language (such as "configura mi radar" or "设置我的雷达"), or asks to set up RoleBand for the first time.
---
<!-- roleband-setup skill, version 4. `roleband connect` installed this file and `roleband radar status` keeps it current; once you edit it, neither changes it. -->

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
- Write nothing before a call. A note such as "I will add that" costs the
  person the time it takes to write, and tells them nothing.

The last answer needs no second call either: once the radar can start, the
patch's answer holds the radar to show (see "The radar to approve").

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
  it settles, and save each. "A senior product manager who wants to become a
  director of product" is `product_program`, `senior` today, aiming for
  `director_plus`. Ask only what you cannot reasonably work out: a wrong
  reading is caught at the end.
  The level is the exception: never guess it (see "The questions").
- **Ask only about what the radar keeps:** the seven answers below. Never the
  size of a team, how many people they lead, their employer or their years.
  Never ask again what they answered; ask only for what is still missing.
- **Short words, short questions,** open, in the person's language. No filler,
  no praise, no step numbers and no progress counts. Anything can be skipped.
- **One topic per message,** the question last, in bold.
- **Never mention this file,** its rules, its name, or the commands you run,
  and never explain why you ask something. The person sees questions, and at
  the end their radar.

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
it never asks about their work again. `current` is an object with `title`,
`employer`, `since` and `level`, and each role in `history` one with `title`,
`employer`, `years` and `line`, where `years` is the span in words, such as
`"2019–2023"`. The reading's own `years` is a number, their years of work in
all; `scope` is one sentence, and the rest are lists of short phrases. The
reading takes no other field.

- **Their own words.** Save the reading and the answers they settle side by
  side, without showing either:
  `echo '{"reading": {"current": {"title": "Senior Data Engineer"}, "history": [{"title": "Data Engineer", "years": "2019–2023"}], "years": 8, "strengths": ["Airflow", "dbt"]}, "source": "spoken"}' | roleband background set --input - --expected-workspace WORKSPACE --idempotency-key KEY --json`.
  It is not confirmed: top picks shows it to them before it relies on it.
- **A CV.** Store it with
  `roleband background add-document --file PATH --expected-workspace WORKSPACE --idempotency-key KEY --json`,
  read it yourself (convert a Word file to text first), and save the answers it
  settles. Show the reading in at most eight lines, say once that an assistant
  they connect can read the file again later, to make a CV, while they share
  their profile with assistants, and ask "Anything wrong or out of date?" This
  reading is the one thing they check in full. Then save it with the
  corrections, `"source": "document"`, the stored file's `document_id` and
  `"confirmed": true`.

## Saving as you go

Save each answer the moment you have it, before the next question, with one
command for everything the message gave:
`roleband radar draft patch --track VALUE --level-now VALUE --level-aim VALUE --expected-workspace WORKSPACE --json`.
The app shows each answer land, and a closed chat loses nothing.
The two levels are the one answer saved only whole: when the person has named
the level they hold but not the one they aim for, keep it and save both
together once they answer, `--level-aim` the same as `--level-now` when they
want no step up. One without the other is refused.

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

**Tracks**, each with its name and titles it holds:
- `management` Management: leading people, at any level, in every kind of work
  but product and program: "Engineering Manager", "VP of Engineering", "Head of
  Sales".
- `product_program` Product & Program: product, program and project roles at
  every level, those who lead them included: "Product Manager", "Director of
  Product", "Technical Program Manager".
- `technical` Technical IC: hands-on engineering, research, data, design and
  other specialist work: "Software Engineer", "Data Scientist", "Product
  Designer".
- `business_customer` Business & Customer: hands-on sales, marketing,
  customer, operations, finance, people and legal work: "Account Executive",
  "Recruiter", "Financial Analyst".

Leading product or program people stays `product_program`: a Director of
Product is filed there. When their words fit two tracks that show different
roles, such as a tech lead who may want to manage, ask once: **"Do you want to
manage the team, or stay hands-on?"**

Work RoleBand does not read, such as nursing, teaching or cooking, fits no
track. Say so in one line and ask whether a kind of work it does read fits
them; never save the nearest track in its place.

**Levels**, lowest first:
- `intern` Intern
- `entry` Entry / Junior
- `mid` Mid-level
- `senior` Senior
- `staff` Staff
- `principal` Principal
- `director_plus` Director+: director, head of, VP and above

The aim is the level they hold when they want no step up.

**Disciplines**, each with titles it holds:
- `engineering_management` Engineering Management: "Engineering Manager",
  "VP of Engineering"
- `product_management` Product Management: "Product Manager", "Group Product
  Manager", "Head of Product"
- `technical_program_management` Technical Program Management (TPM):
  "Technical Program Manager"
- `program_management` Program / Project Management: "Program Manager",
  "Project Manager"
- `ml_ai_research` ML / AI Research: "Research Scientist", "ML Engineer",
  "Applied Scientist"
- `data_science` Data Science & Analytics: "Data Scientist", "Data Analyst",
  "Analytics Engineer"
- `data_engineering` Data Engineering: "Data Engineer"
- `security_engineering` Security: "Security Engineer"
- `infrastructure_sre` Infrastructure / SRE / Systems: "Site Reliability
  Engineer", "DevOps Engineer", "Platform Engineer"
- `hardware_engineering` Hardware / Silicon: "Hardware Engineer", "Firmware
  Engineer"
- `software_engineering` Software Engineering: "Backend Engineer", "iOS
  Engineer", "Tech Lead"
- `design_ux` Design / UX: "Product Designer", "UX Researcher", "Content
  Designer"
- `developer_relations` Developer Relations: "Developer Advocate"
- `solutions_sales_eng` Solutions / Forward-Deployed: "Solutions Architect",
  "Sales Engineer", "Forward Deployed Engineer"
- `technical_writing` Technical Writing: "Technical Writer"
- `it_support` IT / Support Engineering: "IT Support Engineer", "Help Desk
  Technician"
- `sales_business_development` Sales & Business Development: "Account
  Executive", "Business Development Manager", "Partnerships Manager"
- `customer_success` Customer Success & Service: "Customer Success Manager",
  "Implementation Manager"
- `marketing_communications` Marketing & Communications: "Product Marketing
  Manager", "Growth Marketing Manager", "Communications Manager"
- `business_operations_strategy` Business Operations & Strategy: "Business
  Operations Manager", "Chief of Staff", "Procurement Manager"
- `operations_facilities` Operations & Facilities: "Data Center Technician",
  "Facilities Manager"
- `finance_accounting` Finance & Accounting: "Financial Analyst",
  "Accountant", "Controller"
- `people_recruiting` People / HR / Recruiting: "Recruiter", "HR Business
  Partner"
- `legal_policy` Legal / Policy / Compliance: "Legal Counsel", "Compliance
  Manager", "Public Policy Manager"

The discipline is never its own question: save the ones they named, or `all`.
Product and program disciplines go with `product_program` and Engineering
Management with `management`; every other discipline goes with `management` or
`technical`, and the business ones from Sales to Legal with
`business_customer` too.

**Industries**, each with what it holds:
- `ai_ml` AI & Machine Learning: LLMs, applied science
- `cloud_infra` Cloud & Infrastructure: Compute, data centers
- `data_analytics` Data & Analytics: BI, dashboards, pipelines
- `developer_platform` Developer & Productivity Platform: Tooling, APIs, SDKs
- `security_privacy` Security, Privacy & Trust: Fraud, abuse, safety
- `devices_hardware` Devices & Hardware: Chips, wearables, robotics
- `payments_fintech` Payments & Fintech: Billing, wallets, treasury
- `finance_accounting` Finance & Accounting: FP&A, tax, audit
- `health_bio` Health & Life Sciences: Clinical, medical, biotech
- `media_entertainment` Media & Entertainment: Streaming, games, music
- `advertising` Advertising: Ad tech, programmatic
- `marketing_brand` Marketing & Brand: Demand gen, PR, comms
- `retail_commerce` Retail & Commerce: Marketplaces, grocery
- `logistics_fulfillment` Logistics & Fulfillment: Supply chain, warehouses
- `public_sector` Public Sector & Defense: Federal, state, aerospace
- `people_workplace` People & Workplace: HR, recruiting, talent
- `customer_support` Customer Support & Service: Help desk, user ops
- `corporate_operations` Corporate Operations: Strategy, planning, BizOps
- `facilities_realestate` Facilities & Real Estate: Buildings, construction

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
nothing: send it again with the value fixed from the lists above. A discipline
no saved track reads is refused the same way; `error.details.unfiled` names,
for each, the tracks that read it. A place two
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

1. Only when the opening left the level they hold or the one they aim for open,
   as a CV alone always leaves the aim:
   **"What's your level now, and what should the next job be? For example:
   Senior Product Manager now, Director next."** Use their own kind of work in
   the example.
   Then, until both are known, ask only for the half still missing:
   - The level they hold: **"Is that a senior role, or earlier in your career?
     Senior, mid-level, or just starting out?"**
   - The level they aim for: **"What title should your next job have? For
     example: Product Manager again, Senior Product Manager, or Director of
     Product."** Build the three titles from their own title.

   A title tells you the level only when it carries one (Senior, Staff,
   Principal, Lead, Head, Director, VP): "Product Manager" alone does not, so
   ask. The level decides which roles reach their Board, so it is never
   guessed. A skip is still a skip.
2. Whatever the answers so far left open about where:
   **"Would you move for the right job? And does it have to be remote, or are
   some days in an office fine?"** Where you do not know where they are based,
   ask that as the first half.
3. Once: "To keep out jobs that pay too little I need a number. Roughly what do
   you earn now, or what would a new job have to beat? Skip it if you would
   rather not." A skip is saved as `--pay-floor-declined`, without comment.
4. Only when they have not said how wide to look:
   **"Any companies you already have your eye on? And should I look only at
   well-known companies, or at every company I can read?"** When they already
   named companies, ask only the second half.

The world is rarely worth its own question. Save `--world all` unless they
named industries they want or will not touch.

A skip is fine, and never a guess. The radar starts only once it knows the kind
of work, the level and where (`data.can_start`). When one of those is skipped,
say in one line that the scan can start once you have it, here whenever they
like or in the app by hand, and go on with the rest.

## Companies

Names and how wide to look are saved together, from the last question.

| The person said | Save |
|---|---|
| Names ("Monzo or Wise") | The names as they said them with `--companies`, beside the set of the row that fits |
| Only well-known companies, or nothing about how wide | `--company-set well_known` |
| More than the well-known ones ("smaller companies too", "anything in fintech") | `--company-set listed` |
| Every company ("everything", "cast it wide") | `--company-set everything` |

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
`data.can_start` true and nothing you would still ask is open, show the radar
from that answer and make no other call: `data.preview` holds what starting
would do. Show it as one short table, each value by its name from the lists
above, in the person's language, and ask:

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
  The number is `data.preview.following`; name each company of
  `data.preview.named`, and say "every listed company" or "every company RoleBand can
  read" for the wider sets.
- Each text in `data.preview.agreements` goes under the table word for word, as
  written. The person's yes to the scan is their yes to those texts too, and
  only then.
- The message ends with the question. Nothing follows it: no reason for
  asking, no rule, no link.

A correction is saved with `radar draft patch` and shown again as a table.

## Starting

When the person says yes to the radar they were shown:
`roleband radar start --if-revision REVISION --agreements TEXT --expected-workspace WORKSPACE --idempotency-key KEY --json`,
with the `data.revision` of the answer the radar was shown from, and one
`--agreements` for each text of its `data.preview.agreements`, exactly as
shown. Keep the key for
a retry.

| Exit | Code | Do |
|---|---|---|
| 0 | | The radar is set and the first scan is running |
| 2 | `invalid_input` | `error.details.missing` names answers still to give; `unexpected` an agreement to read again: show the radar of `roleband radar status --json` |
| 4 | `setup_finished` | The radar was set in the meantime, in the app or another chat. Say so, and go to the offer |
| 6 | `revision_conflict` | The answers changed after the table was shown, in another chat. Run `roleband radar status --json`, show its new table, and start only after a yes to it |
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
