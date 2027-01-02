# The `roleband` command

`roleband` lets the AI assistant you already use (Claude Code, the Codex app,
or a script of your own) read your radar and keep your job search up to date,
through RoleBand running on your computer. The first part of this page is for
people who use it: getting started, each assistant, what an assistant can read
and change, and every command. The second part, from
[How the command works](#how-the-command-works), is the contract for
contributors.

## Getting started

1. In RoleBand, open **Settings › AI**. On the **Assistant apps** card, turn on
   **Allow assistant apps to connect**. Nothing is shared until you do.
2. Press **Connect** on your assistant's card and run the command it shows,
   once, in a terminal:

   ```bash
   ~/.local/bin/roleband connect claude-code --apply
   ```

   or the same with `codex`. Then restart the assistant. You can also let the
   assistant run commands and ask it to run `~/.local/bin/roleband connect
   --apply` itself: inside an assistant, the command knows which one it is.
   That is the command's full path on a Mac, which does not search
   `~/.local/bin` by itself. `connect` adds the folder to your shell profile
   ([what it writes](#the-command-on-your-path)), so in a new terminal window
   `roleband` is enough. On Windows, type `roleband` from the start: it runs in
   PowerShell or Command Prompt with nothing else to install.
3. Ask your assistant about your search, such as "what's new on my radar?" It
   runs `roleband` for you. To try the command yourself:

   ```bash
   roleband status
   roleband radar summary
   roleband opportunities search --query "staff engineer" --location London
   ```

RoleBand must be running: a command that cannot reach it ends with exit status
3 and never answers from an old copy.

## Claude Code, Codex and your own scripts

**Claude Code.** `connect` installs RoleBand's skills (how to use the command,
Top picks, and first setup) in `~/.claude/skills/` and adds a permission rule,
so Claude Code runs any command that starts with `roleband ` without asking
each time. That rule also runs those commands outside Claude Code's sandbox,
with no limit on the files or network they reach. On Windows a second rule does
the same for Claude Code's PowerShell tool, unless a Bash deny rule keeps that
tool off: turning it back on would free what the Bash rule stops, so `connect`
leaves that choice to you and changes nothing. `connect --print` shows each
change before you make it.

**The Codex app.** `connect` installs the same skills in `~/.codex/skills/` and
turns on `network_access`, which Codex needs to reach RoleBand. Codex has no
setting for this computer alone, so every command Codex runs in its
workspace-write mode gets all network access, not only RoleBand's. When Codex's `sandbox_mode` is `read-only`, the card says the app is
blocked, and changing that is up to you.

**Your own scripts.** Any program that can run a command can use `roleband`:

- `--json` (or `ROLEBAND_AGENT=1` in the environment) prints one JSON object:
  `ok`, `data`, `error` (`code`, `message`, `retryable`, `details`,
  `next_actions`), `meta` and `warnings`. The exit status says how it went
  ([Exit status](#exit-status)). Without `--json`, a terminal gets text for a
  person and anything else gets JSON. Every command answers one object, so
  `--format ndjson` is refused.
- A long list comes in pages, and each command's reference names how it goes
  on: most pass `meta.next_cursor` back as `--cursor`; `changes list` passes
  `next_since` back as `--since`.
- A change that takes `--if-revision` names the revision it read; when the
  record moved since, it is refused as `revision_conflict` (exit status 6).
  Read it again and decide again.
- A change that takes `--idempotency-key` is sent under one key, so it never
  happens twice. The command resends it itself after a lost reply. To retry
  later, pass the same `--idempotency-key` and `--expected-workspace`, from the
  answer's `meta.idempotency_key` and `meta.expected_workspace`.
- A change without one (following or unfollowing companies, the next pick, a
  first setup answer) names what it sets: sending it again changes nothing,
  and the command does not resend it after a lost reply.
- `--input @input.json` (or `--input -` for standard input) gives the input as
  one JSON object, for nested fields or a `null`.
- `roleband tools export --dialect anthropic` (or `openai`) writes every
  command you may call as tool definitions for an agent you build yourself.

A script run in a plain terminal is **Other app** on the Settings card. A
script that Claude Code or Codex runs counts as that app.

## What an assistant can read and change

**One switch.** **Allow assistant apps to connect** lets every connected app
read your radar and make every kind of change listed under
[Kinds of change](#kinds-of-change). It is off until you turn it on, and off
again stops every app at once.

**Customize.** The gear beside the switch opens **What all apps get**
(**Customize** on the Activity screen takes you to it):

- Each kind of data (**Postings**, **Market statistics**, **Progress and
  notes**, **Offer**, **Profile**) can go to **Any AI model**, **Local AI only**
  or **Not shared**. Local AI only keeps it from assistant apps: only AI that
  runs on this computer reads it.
- Each kind of change (**Tracking progress**, **Keeping findings**, **Tuning
  the radar**, **Controlling collection**) is **On** or **Off**.

The gear on an app's own card opens **What *app* gets**, which holds back more
from that app alone; it never gives an app what all apps are kept from. A
change applies to the next call. A call that a setting refuses ends with exit
status 4 and names the setting that refused it.

**Each app's own access.** `connect` gives each app a credential of its own,
kept in the app's folder, so RoleBand knows which app made each call. The first
one works at once. When an app connects again with a new one (another
computer account, a deleted folder), its card shows **Allow**, and the app's
calls wait (exit status 7) until you press it. **Revoke access**, under the
app's gear, stops that app at once and leaves the others working; to use it
again, connect it and allow it on its card. Your own scripts hold no
credential: they get what **Other app** gets.

**What no assistant does.** No command sends a message, applies to a job,
contacts anyone, deletes your data or changes these settings. Two commands
reach beyond RoleBand, and only to read public careers pages:
`sources inspect` and `recipes validate`. Some changes
wait for you in the conversation: following a company whose careers site
limits automated collection needs your yes to the text RoleBand shows, and a
scheduled run never changes where Top picks looks or which companies RoleBand
follows. An assistant sets up your radar's filters only once, at first setup.
Every command that reaches the app, and every refusal, is listed under
**Activity**; `roleband capabilities --offline` reads only the client's own
index and is not.

## Moving from the MCP server

RoleBand's MCP server is gone and the `roleband` command replaces it: remove
the `roleband` server from your assistant's MCP settings and run `roleband
connect` ([details](#hosts-set-up-for-the-mcp-server)).

## Command reference

Every command, with its arguments and options, as `roleband <command> --help`
prints them. Commands that read or change your data name the operation they
call, what they read and which [kind of change](#kinds-of-change) they make.

<!-- BEGIN command reference: generated by backend/scripts/gen_cli_reference.py, do not edit -->

### Options every command takes

- `--format VALUE`: human, json or ndjson (default: human on a terminal, else json). One of `human`, `json`, `ndjson`.
- `--json`: same as --format json.
- `--non-interactive`: never prompt or open anything.
- `--context NAME`: the named engine to call.
- `--timeout DURATION`: total deadline, such as 15s (default 15s).
- `--expected-workspace WORKSPACE`: require this workspace; retain it when retrying a write.

`ROLEBAND_AGENT=1` in the environment selects `json` output unless an option says otherwise.

### Exit status

| Status | Means | Codes |
|---|---|---|
| 0 | Success. | — |
| 1 | An internal error. | `internal_error` |
| 2 | The input is wrong, or names something this command or engine does not have. | `invalid_arguments`, `invalid_input`, `unknown_operation`, `unsupported_operation`, `context_required`, `context_not_found`, `context_invalid`, `unsupported_host` |
| 3 | No engine answered, or the connection to it failed. | `engine_unavailable` (retry), `engine_not_ready` (retry), `transport_error` (retry), `transport_unverified`, `workspace_mismatch` |
| 4 | Your settings refuse it. | `access_disabled`, `writes_disabled`, `category_disabled`, `mode_off`, `brief_required`, `setup_finished`, `credential_revoked`, `credential_unknown` |
| 5 | Not found. | `not_found` |
| 6 | The record changed since it was read, or the key was used for another request. | `revision_conflict`, `idempotency_conflict` |
| 7 | A person has to decide. | `approval_required`, `needs_the_person`, `credential_pending` |
| 8 | Out of time or budget. | `deadline_exceeded` (retry), `rate_limited` (retry) |
| 9 | Part of it was done. | `partial_result`, `operation_cancelled` |
| 10 | The command and the engine do not speak the same contract. | `contract_incompatible` |
| 130 | Interrupted. | `interrupted` |

A code marked (retry) may succeed when the same call is sent again.

### Kinds of change

Each command that changes your data belongs to one kind of change, which Settings › AI turns on or off for all apps or for one.

| Kind of change | Commands |
|---|---|
| Tracking progress | `offer notes patch`, `pursuits draft-cv`, `pursuits patch`, `pursuits propose`, `pursuits save`, `pursuits save-cv-notes`, `steps add`, `steps done`, `steps edit`, `steps undo` |
| Keeping findings | `told forget`, `told save` |
| Tuning the radar | `background add-document`, `background set`, `brief patch`, `duplicates decide`, `picks begin`, `picks decide`, `picks finish`, `picks next`, `picks scope patch`, `picks switch`, `radar draft patch`, `radar filters patch`, `radar start` |
| Controlling collection | `companies follow`, `companies follow-set`, `companies unfollow`, `recipes draft save` |

### The command's own commands

#### `roleband status`

Name the workspace and engine this context reaches.
Operation `status`.

```
roleband status
```

#### `roleband capabilities`

List the operations the engine offers.
Operation `capabilities`.

```
roleband capabilities [options]
```

- `--offline`: read the bundled index; ask no engine.
- `--tier VALUE`: only the operations in this tool tier. One of `small`, `standard`, `full`.
- `--view VALUE`: summary (default: ids and summaries) or full (each operation's metadata). One of `summary`, `full`.

#### `roleband describe`

Describe one operation's schemas and effects.
Operation `describe`.

```
roleband describe OPERATION [options]
```

- `OPERATION`: a dotted operation id, such as status.
- `--offline`: read the bundled index; ask no engine.
- `--view VALUE`: summary (default: how to call it) or full (adds the output schema). One of `summary`, `full`.

#### `roleband connect`

Set up an agent host to run roleband without asking each time.

```
roleband connect [HOST] [options]
```

- `[HOST]`: claude-code or codex; left out inside a host, the host it runs in.
- `--print`: show what would change; change nothing.
- `--apply`: make those changes, keeping a backup of each changed file.
- `--no-shell-profile`: leave your shell profile alone; show the line that puts roleband on your PATH instead.

#### `roleband tools export`

Write the operations you may call as tool definitions for your own agent.

```
roleband tools export --dialect VALUE [options]
```

- `--dialect VALUE` (required): openai (OpenAI-compatible servers) or anthropic. One of `openai`, `anthropic`.
- `--tier VALUE`: small, standard or full (default full: every operation). One of `small`, `standard`, `full`.
- `--offline`: export every bundled operation of the tier; ask no engine.
- `--output FILE`: write the definitions to FILE instead of stdout.
- `--overwrite`: replace FILE if it exists.

### applications

Applications by stage, and the interview calendar.

#### `roleband applications board`

List the application board: each application's stage, next step and next interview.
Operation `applications.board`. Reads **Progress and notes**, **Postings**.

```
roleband applications board [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page, read with the same stage.
- `--stage VALUE`: Only the applications at this stage. One of `saved`, `researching`, `networking`, `applied`, `interviewing`, `offer`, `accepted`, `declined`, `withdrawn`, `rejected`, `role_closed`.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband applications calendar`

List the interviews and dated next steps in a span of up to six weeks, soonest first.
Operation `applications.calendar`. Reads **Progress and notes**.

```
roleband applications calendar --end END --start START [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page, read with the same span.
- `--end END` (required): The instant the span stops before, with its offset; at most 42 days after start.
- `--start START` (required): The span's first instant, with its offset.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### background

The person's background.

#### `roleband background add-document`

Store the file the person gave about themselves (a CV), as it is. The command reads it with --file; the engine never parses it.
Operation `background.add_document`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband background add-document --file PATH [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--file PATH` (required): the file to send, read from this computer as it is.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband background document-file`

Read back the bytes of the file the person gave about themselves (a CV), in parts, with the file's hash.
Operation `background.document_file`. Reads **Profile**.

```
roleband background document-file [options]
```

- `--document-id DOCUMENT_ID`: The stored file's id, as background.get gives it. Left out, the file named by the newest reading that names one still held, or the last file stored when none does.
- `--file-from FILE_FROM`: Read the file from this byte on, as continue_with gives it.
- `--file-sha256 FILE_SHA256`: The manifest's sha256, as continue_with gives it, so parts of two files are never joined.
- `--tier VALUE`: The caller's tool tier, which bounds one part of the file. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--output FILE`: write the whole document to FILE, read in every part and checked against its hash, and answer with its path, size and hash instead of its text.
- `--overwrite`: with --output, replace a file already there.

#### `roleband background get`

Read the newest reading of the person's background, and whether they confirmed it.
Operation `background.get`. Reads **Profile**.

```
roleband background get [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband background set`

Save a reading of the person's background as a new version. Set confirmed only after the person agreed to it.
Operation `background.set`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband background set --source VALUE [options]
```

- `--confirmed` / `--no-confirmed`: True only after the person agreed to this reading in the chat.
- `--document-id DOCUMENT_ID`: The stored file the reading came from.
- `--source VALUE` (required): document (read from a file), spoken (the person described it), minimal (three facts only). One of `document`, `spoken`, `minimal`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

### brief

What the person wants from a move.

#### `roleband brief get`

Read the person's brief: what they want from a move, with the revision a patch must name.
Operation `brief.get`. Reads **Profile**.

```
roleband brief get [options]
```

- `--number NUMBER`: One version by its number, instead of `which`.
- `--view VALUE`: summary leaves the parts out: the plain text and the item ids only. schema adds the JSON Schema every part of a patch is checked against. Default full. One of `full`, `summary`, `schema`.
- `--which VALUE`: current (the draft when there is one, else the active brief), active, or draft. Default current. One of `current`, `active`, `draft`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband brief history`

List the brief's versions, newest first, with who made each and why.
Operation `brief.history`. Reads **Profile**.

```
roleband brief history [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband brief patch`

Change parts of the brief: a part given replaces that part, a part left out stays. Changing the active brief makes a new version.
Operation `brief.patch`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband brief patch --if-revision IF_REVISION --reason REASON [options]
```

- `--activate` / `--no-activate`: Make the draft the active brief, once the person confirmed it.
- `--calibrated` / `--no-calibrated`
- `--gaps GAPS`: What is not known. Repeat for more.
- `--if-revision IF_REVISION` (required): The revision of the brief you read (brief.get); 0 when there is none yet.
- `--reason REASON` (required): One line: why this change.
- `--run RUN`: The open run this change belongs to. Only the routine gives it, and it may then change pulls, tradeoffs, examples and proposed_rules only.
- `--summary SUMMARY`: The whole brief in plain words, at most fifteen lines.
- `--target VALUE`: draft (start or change the draft) or active (a new active version). Left out: the draft when there is one, else the active brief. One of `draft`, `active`.
- `--urgency URGENCY`: not_looking, open, active or between_roles.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

### changes

What changed since a position.

#### `roleband changes list`

List what changed after a position, in commit order: new, closed, reopened and reposted postings, stated-pay changes, pursuit actions falling due and the health of built-in and plugin sources.
Operation `changes.list`. Reads **Postings**, **Progress and notes**.

```
roleband changes list [options]
```

- `--kinds VALUE`: Only these kinds; every kind the person shares when left out. A since read keeps the kinds of the read it continues. Repeat for more. One of `new`, `closed`, `reopened`, `reposted`, `stated_pay_changed`, `pursuit_due`, `source_health`, `plugin_source_health`.
- `--limit LIMIT`: Events on one page. Default 20.
- `--since SINCE`: The next_since of the previous page: the read continues after it, in commit order, with the same kinds. Without it the read starts at start_time, or at the oldest change kept. A read made while pursuits are not shared can move past pursuit due times that passed meanwhile; those are not caught up when sharing turns back on.
- `--start-time START_TIME`: Without since: start with the changes recorded at or after this time, with its UTC offset. Pursuits whose next action fell due from this time on are included. Later reads with the since this read gives keep the bound.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### companies

Companies to find, follow and read.

#### `roleband companies facts list`

Every claim every source made about a company's facts, with its basis and trust: the evidence behind a conflict.
Operation `companies.facts.list`. Reads **Market statistics**.

```
roleband companies facts list COMPANY [options]
```

- `COMPANY`: The company's slug, as companies.list returns it.
- `--cursor CURSOR`: The next_cursor of the previous page, read with the same filters.
- `--field FIELD`: Only the claims about this fact, such as headcount.
- `--limit LIMIT`: Most rows on one page. Default 20.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies find`

Find any company the person can follow by name, followed or not, with its slug and whether following needs their agreement.
Operation `companies.find`. Reads **Postings**.

```
roleband companies find --query QUERY [options]
```

- `--limit LIMIT`: Most companies to answer. Default 10.
- `--query QUERY` (required): Words of the company's name, as the person says it (case, spaces and punctuation set aside).
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies follow`

Follow a company, so its open roles are collected; one that needs the person's agreement asks for it first.
Operation `companies.follow`. Changes your data under **Controlling collection**; reads **Postings**.

```
roleband companies follow COMPANY [options]
```

- `COMPANY`: The company's slug, as companies.find returns it.
- `--agreement AGREEMENT`: Only for a company that needs the person's agreement: the text from details.agreement of the approval_required answer, sent back exactly, and only after the person said yes to it.
- `--run RUN`: The open routine run making this call. A routine run never changes what is followed: it is refused.
- `--scan-on-schedule` / `--no-scan-on-schedule`: Only for a company read at the person's direction: true scans it on the regular schedule, false only when the person asks. Left out, a first follow scans on schedule and a later one keeps the choice made before.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies follow-set`

Follow a set of companies in one decision: the curated list, every listed company, or everything; one agreement covers the set.
Operation `companies.follow_set`. Changes your data under **Controlling collection**; reads **Postings**.

```
roleband companies follow-set --set VALUE [options]
```

- `--agreement AGREEMENT`: The set's agreement text exactly as the person was shown it, sent only after their yes.
- `--run RUN`: The open routine run making this call. A routine run never changes what is followed: it is refused.
- `--set VALUE` (required): well_known: the curated list a new install follows; listed: every company on RoleBand's lists; everything: those and every other company RoleBand can scan. One of `well_known`, `listed`, `everything`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies get`

One company's profile: facts with their source and basis, pay, price; or its benefits or places.
Operation `companies.get`. Reads **Market statistics**.

```
roleband companies get COMPANY [options]
```

- `COMPANY`: The company's slug, as companies.list returns it.
- `--cursor CURSOR`: benefits and locations: the next_cursor of the previous page.
- `--limit LIMIT`: benefits and locations: most rows on one page. Default 20.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--view VALUE`: profile (facts, pay, price), or benefits or locations whole, a page at a time. Default profile. One of `profile`, `benefits`, `locations`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies list`

The companies the person follows, filtered as the Companies screen filters them; one page of rows.
Operation `companies.list`. Reads **Market statistics**.

```
roleband companies list [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page, read with the same filters.
- `--limit LIMIT`: Most rows on one page. Default 20.
- `--needs-review` / `--no-needs-review`: Only companies whose facts need a person's review.
- `--query QUERY`: Words a company's name, slug or ticker contains, as the Companies search box matches.
- `--researched` / `--no-researched`: Only companies the level atlas researched (true), or only the others (false).
- `--sector SECTOR`: Sectors, by slug; repeat for more. Any one matches.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies prices get`

A listed company's daily share price bars over a range, with the latest quote.
Operation `companies.prices.get`. Reads **Market statistics**.

```
roleband companies prices get COMPANY [options]
```

- `COMPANY`: The company's slug, as companies.list returns it.
- `--cursor CURSOR`: The next_cursor of the previous page.
- `--range VALUE`: How far back: 1m, 3m, 6m or 1y. Default 3m. One of `1m`, `3m`, `6m`, `1y`.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband companies unfollow`

Stop following a company: it is no longer scanned and its roles leave the radar; its history is kept.
Operation `companies.unfollow`. Changes your data under **Controlling collection**; reads **Postings**.

```
roleband companies unfollow COMPANY [options]
```

- `COMPANY`: The company's slug, as companies.find or companies.list returns it.
- `--run RUN`: The open routine run making this call. A routine run never changes what is followed: it is refused.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### context

One opportunity in one packet.

#### `roleband context export`

Export one opportunity's posting text, pay evidence, company facts and pursuit as a hashed packet.
Operation `context.export`. Reads **Postings**, **Market statistics**, **Progress and notes**.

```
roleband context export OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity's id, as search returns it.
- `--packet-from PACKET_FROM`: Read the packet from this character on, as continue_with gives it; the parts joined are the packet.
- `--packet-sha256 PACKET_SHA256`: The manifest's packet_sha256 of the parts read so far, as continue_with gives it. A packet that changed since is refused, so parts of two packets are never joined.
- `--tier VALUE`: The caller's tool tier, which bounds one part of the packet. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--output FILE`: write the whole document to FILE, read in every part and checked against its hash, and answer with its path, size and hash instead of its text.
- `--overwrite`: with --output, replace a file already there.

### doctor

The engine's checks and settings.

#### `roleband doctor`

Diagnose the engine: its checks and the settings it runs with, secrets and outside paths redacted.
Operation `doctor`. Reads **Postings**.

```
roleband doctor [options]
```

- `--tier VALUE`: The caller's tool tier, which bounds the report. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### duplicates

Duplicate postings to decide.

#### `roleband duplicates decide`

Record verdicts on duplicate pairs, each with a one-line reason; unsure leaves a pair for the person. A pair the person decided is never changed.
Operation `duplicates.decide`. Changes your data under **Tuning the radar**; reads **Postings**, **Progress and notes**.

```
roleband duplicates decide [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband duplicates queue`

List the duplicate pairs worth deciding, the person's own roles first, each with what differs between its two postings.
Operation `duplicates.queue`. Reads **Postings**, **Market statistics**, **Progress and notes**.

```
roleband duplicates queue [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page, read with the same filters.
- `--limit LIMIT`: Most pairs on one page. Default 10.
- `--mine` / `--no-mine`: Only pairs with a posting the person saved or pursues.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### insights

Market figures: roles, pay, trends.

#### `roleband insights compensation`

Show the yearly base pay employers post per country and level, and how many open roles state pay.
Operation `insights.compensation`. Reads **Market statistics**.

```
roleband insights compensation [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights demand`

Show where roles are open now, by company and place, and which opened and came down in the last days.
Operation `insights.demand`. Reads **Market statistics**.

```
roleband insights demand [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights disclosure-trends`

Show day by day how many open roles state a pay range, and the median range they state.
Operation `insights.disclosure_trends`. Reads **Market statistics**.

```
roleband insights disclosure-trends [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--days DAYS`: The window in days; 0 is all history. Default 90.
- `--dim VALUE`: One series overall, or one per company or level. Default overall. One of `overall`, `company`, `level`.
- `--side VALUE`: Which companies: all, yours or other. Default all. One of `all`, `yours`, `other`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights history`

Say how far back the radar has read the companies in scope, which bounds every window.
Operation `insights.history`. Reads **Market statistics**.

```
roleband insights history [options]
```

- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights levels`

Show how each company names each level band, and which levels each track can hold.
Operation `insights.levels`. Reads **Market statistics**.

```
roleband insights levels [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights offer-terms`

List the offer terms companies state: equity vehicle, vesting, bonus rule and the last stored share price.
Operation `insights.offer_terms`. Reads **Market statistics**.

```
roleband insights offer-terms [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights overview`

Count the open roles, the roles that opened and came down in a window, and the skills most asked for.
Operation `insights.overview`. Reads **Market statistics**, **Progress and notes**.

```
roleband insights overview [options]
```

- `--days DAYS`: The window in days; 0 is all time. Default 30.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights pay-table`

Compare the companies hiring at one level in one country: the pay each posts, and estimates kept apart.
Operation `insights.pay_table`. Reads **Market statistics**.

```
roleband insights pay-table --country COUNTRY --level VALUE [options]
```

- `--country COUNTRY` (required): An ISO 3166-1 alpha-2 country code.
- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--level VALUE` (required): The level band to compare companies at. One of `intern`, `entry`, `mid`, `senior`, `staff`, `principal`, `director_plus`.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--skill SKILL`: Narrow the companies to roles naming this skill (its slug).
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights pay-trends`

Show estimated pay percentiles day by day, overall or per company, level or discipline.
Operation `insights.pay_trends`. Reads **Market statistics**.

```
roleband insights pay-trends [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--days DAYS`: The window in days; 0 is all history. Default 90.
- `--dim VALUE`: One series overall, or one per company, level or discipline. Default overall. One of `overall`, `company`, `level`, `family`.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights skills`

Rank the skills open roles ask for, in a slice against the whole market.
Operation `insights.skills`. Reads **Market statistics**.

```
roleband insights skills [options]
```

- `--company COMPANY`: Narrow the slice to these companies. Repeat for more.
- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--limit LIMIT`: How many skills to rank. Default 30.
- `--location LOCATION`: Narrow the slice to these places; vocabulary.list kind=location lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights trajectory`

Show each company's typical pay package split into base, bonus and equity, and where each part comes from.
Operation `insights.trajectory`. Reads **Market statistics**.

```
roleband insights trajectory [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband insights velocity`

Show how many roles opened and came down in a window, and how long roles stay posted.
Operation `insights.velocity`. Reads **Market statistics**.

```
roleband insights velocity [options]
```

- `--cursor CURSOR`: Read on from where an answer stopped, as its continue_with gives it.
- `--days DAYS`: The window in days; 0 is all time. Default 30.
- `--family FAMILY`: Narrow to these disciplines (role families); vocabulary.list kind=family lists them. Repeat for more.
- `--side VALUE`: Which companies: all, yours (the ones you picked) or other (followed through the market sweep). Default all. One of `all`, `yours`, `other`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### offer

The person's offers.

#### `roleband offer compare`

Read an application's offer against the pay the posting states and the pay estimated for the role, kept apart, with a ref for each figure.
Operation `offer.compare`. Reads **Offer**, **Progress and notes**, **Postings**, **Market statistics**.

```
roleband offer compare OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity whose application holds the offer.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband offer get`

Read the person's own offer and the private-company valuations they entered.
Operation `offer.get`. Reads **Offer**.

```
roleband offer get [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page: the valuations after it, by company slug.
- `--tier VALUE`: The caller's tool tier, which bounds the page of valuations. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband offer notes patch`

Replace an application's offer notes against the revision read, citing the figures offer.compare names. The terms stay the person's.
Operation `offer.notes.patch`. Changes your data under **Tracking progress**; reads **Offer**, **Progress and notes**, **Postings**, **Market statistics**.

```
roleband offer notes patch OPPORTUNITY_ID --if-revision IF_REVISION --notes NOTES [options]
```

- `OPPORTUNITY_ID`: The opportunity whose application holds the offer.
- `--if-revision IF_REVISION` (required): The offer's revision as offer.compare read it. An offer that moved since is not changed.
- `--notes NOTES` (required): Replaces the offer's negotiation notes; null clears them. Cite a figure by its ref in square brackets, as offer.compare names it: [offer:4821:base].
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

### opportunities

Open roles to search and read.

#### `roleband opportunities duplicates`

A posting's decks: its reposts, twins and place set, each posting kept apart with why it is there.
Operation `opportunities.duplicates`. Reads **Postings**, **Market statistics**, **Progress and notes**.

```
roleband opportunities duplicates OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity's id, as search returns it.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband opportunities get`

Read one opportunity in a declared view: summary, detail with its text, or evidence.
Operation `opportunities.get`. Reads **Postings**, **Market statistics**, **Progress and notes**.

```
roleband opportunities get OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity's id, as search returns it.
- `--description-from DESCRIPTION_FROM`: Detail view only: read the description from this character on, as an excerpt's continue_with gives it. The pursuit's notes are then left to pursuits.get.
- `--tier VALUE`: The caller's tool tier, which bounds a detail view. Default small. One of `small`, `standard`, `full`.
- `--view VALUE`: summary, detail (adds the text) or evidence. Default summary. One of `summary`, `detail`, `evidence`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband opportunities get-many`

Read several opportunities by id in one call, as search's summary rows.
Operation `opportunities.get_many`. Reads **Postings**, **Market statistics**, **Progress and notes**.

```
roleband opportunities get-many --ids IDS [options]
```

- `--ids IDS` (required): Opportunity ids, as search returns them; 1 to 100. A repeated id is read once.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband opportunities history`

How long a posting has been listed and why: every dated event and the role's other postings.
Operation `opportunities.history`. Reads **Postings**, **Progress and notes**.

```
roleband opportunities history OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity's id, as search returns it.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband opportunities reality`

Whether a posting may be a standing one: the verdict and each criterion with its threshold.
Operation `opportunities.reality`. Reads **Postings**, **Progress and notes**.

```
roleband opportunities reality OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity's id, as search returns it.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband opportunities search`

Search the Board's open roles with its filters and sorts; one page of summary rows.
Operation `opportunities.search`. Reads **Postings**, **Market statistics**, **Progress and notes**, **Profile**.

```
roleband opportunities search [options]
```

- `--base-pay-max BASE_PAY_MAX`: Highest yearly base in US dollars, converted as base_pay_min is.
- `--base-pay-min BASE_PAY_MIN`: Lowest yearly base in US dollars, as the Board's pay filter. Pay in another currency, by the hour or by the month is converted roughly; a role whose base is not known is left out.
- `--company COMPANY`: Companies, by slug or name; repeat for more.
- `--cursor CURSOR`: The next_cursor of the previous page, read with the same filters and sort.
- `--discloses-pay` / `--no-discloses-pay`: Only postings that state a pay band.
- `--domain DOMAIN`: Domains (worlds), by slug or name. Repeat for more.
- `--family FAMILY`: Role families, by slug or name. Repeat for more.
- `--level-band LEVEL_BAND`: Level bands, such as senior or staff. Repeat for more.
- `--limit LIMIT`: Most rows on one page. Default 20.
- `--listed-within-days LISTED_WITHIN_DAYS`: Only postings listed within this many days, by the age each row shows.
- `--location LOCATION`: Places, by slug or a name people use, such as London or USA. Repeat for more.
- `--minimum-estimated-pay MINIMUM_ESTIMATED_PAY`: Lowest estimated pay in US dollars a year: the estimated total, else the estimated base. Another currency is converted roughly.
- `--order VALUE`: Ignored by best_match. Default desc. One of `asc`, `desc`.
- `--query QUERY`: Words to search for, as in the Board's search box.
- `--saved-only` / `--no-saved-only`: Only roles the person saved.
- `--sort VALUE`: Default: best_match with a query, else newest. One of `best_match`, `newest`, `age`, `pay`, `estimated_pay`, `level`, `company`, `title`, `location`.
- `--tier VALUE`: The caller's tool tier, which bounds the page. Default small. One of `small`, `standard`, `full`.
- `--track TRACK`: Tracks, such as ic or management. Repeat for more.
- `--workplace-type WORKPLACE_TYPE`: onsite, remote, hybrid, unclear (the posting contradicts itself) or unknown. Repeat for more.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband opportunities similar`

Open roles whose text is nearest one posting's, best first, as search's summary rows.
Operation `opportunities.similar`. Reads **Postings**, **Market statistics**, **Progress and notes**.

```
roleband opportunities similar OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity's id, as search returns it.
- `--limit LIMIT`: Most similar roles to name. Default 8.
- `--scope VALUE`: within (the same company), cross (other companies) or all. Default cross. One of `within`, `cross`, `all`.
- `--tier VALUE`: The caller's tool tier, which bounds the answer. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### picks

Top picks to judge, and their mode.

#### `roleband picks begin`

Open a run of the judge: the brief, this month's picks, the person's reactions since the last run, and the postings to judge, best fit first.
Operation `picks.begin`. Changes your data under **Tuning the radar**; reads **Profile**, **Postings**, **Market statistics**, **Progress and notes**.

```
roleband picks begin [options]
```

- `--limit LIMIT`: Most postings in the first batch. Default 50.
- `--model MODEL`: Your own model's name.
- `--trial` / `--no-trial`: The trial at the end of setup: every open role the hard rules leave, its verdicts kept apart.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband picks decide`

Record verdicts on a run's postings: pick, near_miss or pass, each reason a plain sentence with its opening fact marked. A refused verdict leaves the others alone.
Operation `picks.decide`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband picks decide --brief-version BRIEF_VERSION --run RUN [options]
```

- `--brief-version BRIEF_VERSION` (required): The version of the brief you judged against.
- `--run RUN` (required): The open run, as picks.begin named it.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband picks finish`

Close a run: finished, or stopped with a line saying why.
Operation `picks.finish`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband picks finish --outcome VALUE --run RUN [options]
```

- `--note NOTE`: Why it stopped; a stopped run needs one.
- `--outcome VALUE` (required): finished, or stopped when you ended early. One of `finished`, `stopped`.
- `--run RUN` (required)
- `--tokens TOKENS`: Tokens the run used, as you count them.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband picks list`

Read the verdicts that stand: picks, near misses, passes, or the picks the person removed with their reason, each with what the person did about it.
Operation `picks.list`. Reads **Profile**, **Postings**, **Progress and notes**.

```
roleband picks list [options]
```

- `--days DAYS`: How far back near misses and passes go. Default 7.
- `--limit LIMIT`: Default 50.
- `--view VALUE`: picks, near_misses, passed, or removed (picks the person hid, with why). Default picks. One of `picks`, `near_misses`, `passed`, `removed`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband picks next`

Get the next batch of an open run and record each posting's first handoff.
Operation `picks.next`. Changes your data under **Tuning the radar**; reads **Postings**, **Market statistics**.

```
roleband picks next --cursor CURSOR --run RUN [options]
```

- `--cursor CURSOR` (required): The next_cursor of the batch before.
- `--limit LIMIT`: Default 50.
- `--run RUN` (required): The run, as picks.begin named it.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband picks preflight`

Check the brief against where top picks looks, the followed companies and the open roles: typed issues with exact counts and ready fixes, empty when they agree. Read only; any step of setup.
Operation `picks.preflight`. Reads **Profile**, **Postings**.

```
roleband picks preflight [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband picks samples`

A few postings from the person's own Radar, chosen for contrast, to learn their reactions from.
Operation `picks.samples`. Reads **Postings**, **Market statistics**.

```
roleband picks samples [options]
```

- `--limit LIMIT`: Default 8.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband picks scope get`

Read where top picks looks: its own roles, levels, places and work modes, apart from the Board's filters, with the open roles they let through and where they differ from the Board.
Operation `picks.scope.get`. Reads **Profile**.

```
roleband picks scope get [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband picks scope patch`

Change where top picks looks by adding or removing roles, levels, places or work modes; the Board stays as it is. Only with the person, after their yes; a dry run answers the counts first.
Operation `picks.scope.patch`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband picks scope patch --if-revision IF_REVISION [options]
```

- `--add-levels ADD_LEVELS`: Level bands to add (vocabulary.list kind level_band; unstated for roles with no stated level), or all. Repeat for more.
- `--add-places ADD_PLACES`: Places to add (vocabulary.list kind location), or all. Repeat for more.
- `--add-work-modes ADD_WORK_MODES`: Work modes to add (vocabulary.list kind workplace_type), or all. Repeat for more.
- `--dry-run` / `--no-dry-run`: Answer the change and its counts, and save nothing.
- `--if-revision IF_REVISION` (required): The revision of the scope you read (picks.scope.get).
- `--remove-levels REMOVE_LEVELS`: Level bands to remove. Repeat for more.
- `--remove-places REMOVE_PLACES`: Places to remove. Repeat for more.
- `--remove-work-modes REMOVE_WORK_MODES`: Work modes to remove. Repeat for more.
- `--run RUN`: The open routine run making this change. A routine run may not change the scope: it is refused.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband picks status`

Where top picks stands: the mode, the next setup step and what setup has saved, what the app already knows about the person, the routine's health, the budget and the daily volume.
Operation `picks.status`. Reads **Profile**, **Progress and notes**.

```
roleband picks status [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband picks switch`

Turn top picks on or off, record which assistant runs the routine and when, or change how many roles are read a day. On needs an active brief.
Operation `picks.switch`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband picks switch [options]
```

- `--daily-cap DAILY_CAP`: The most roles read in a day, when the person asks to change it; the rest wait for the next day.
- `--routine-host VALUE`: The assistant that runs the routine. One of `claude-code`, `codex`.
- `--schedule SCHEDULE`: When it runs, in words, such as 'daily 09:30 and 17:30'.
- `--state VALUE`: on or off; left out, the mode stays as it is. One of `on`, `off`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

### pursuits

Saved and pursued roles.

#### `roleband pursuits cv-notes`

Read the notes on the CV for a pursuit: the open questions, how each thing the posting asks stands in the CV, and the score; and what the person told an assistant about themselves, for this role and for others.
Operation `pursuits.cv_notes`. Reads **Progress and notes**, **Profile**, **Postings**.

```
roleband pursuits cv-notes OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity the CV is for.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband pursuits document-file`

Read the bytes of one of a pursuit's CVs or cover letters, in parts, with the file's hash.
Operation `pursuits.document_file`. Reads **Progress and notes**, **Profile**.

```
roleband pursuits document-file OPPORTUNITY_ID DOCUMENT_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `DOCUMENT_ID`: The document's id, as pursuits.documents gives it.
- `--file-from FILE_FROM`: Read the file from this byte on, as continue_with gives it.
- `--file-sha256 FILE_SHA256`: The manifest's sha256, as continue_with gives it, so parts of two files are never joined.
- `--tier VALUE`: The caller's tool tier, which bounds one part of the file. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--output FILE`: write the whole document to FILE, read in every part and checked against its hash, and answer with its path, size and hash instead of its text.
- `--overwrite`: with --output, replace a file already there.

#### `roleband pursuits documents`

List a pursuit's CV and cover letter: the drafts, every application sent with the copies that went, and the reading of the person's background each file was made from.
Operation `pursuits.documents`. Reads **Progress and notes**, **Profile**.

```
roleband pursuits documents OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband pursuits draft-cv`

Put a CV you made for a pursuit on the role, where it waits for the person to review it. It takes the place of your last draft and never of a CV the person chose. The command reads it with --file.
Operation `pursuits.draft_cv`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Profile**.

```
roleband pursuits draft-cv OPPORTUNITY_ID --file PATH [options]
```

- `OPPORTUNITY_ID`: The opportunity the CV is for. It must be in the person's pipeline.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--file PATH` (required): the file to send, read from this computer as it is.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband pursuits get`

Read one pursuit, notes included, by the opportunity it is about.
Operation `pursuits.get`. Reads **Progress and notes**, **Postings**.

```
roleband pursuits get OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband pursuits list`

List the pursuits with their stage, priority, notes and next action, the most urgent first.
Operation `pursuits.list`. Reads **Progress and notes**, **Postings**.

```
roleband pursuits list [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page, read with the same stage. It resumes after that page's last pursuit in the current order, with no snapshot: a pursuit re-prioritised during paging can be skipped or read twice, so read from the first page for a whole list.
- `--limit LIMIT`: Pursuits on one page. Default 50.
- `--stage VALUE`: Only pursuits at this stage. One of `saved`, `researching`, `networking`, `applied`, `interviewing`, `offer`, `accepted`, `declined`, `withdrawn`, `rejected`, `role_closed`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband pursuits patch`

Change a pursuit's stage, priority, notes or next action against the revision read. A field sent as null is cleared; a field left out is kept.
Operation `pursuits.patch`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Postings**.

```
roleband pursuits patch OPPORTUNITY_ID --if-revision IF_REVISION [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `--if-revision IF_REVISION` (required): The revision you read (pursuits.get or pursuits.list); 0 when the role has no pursuit yet. A pursuit that moved since is not changed.
- `--next-action NEXT_ACTION`: The next step. null clears it; leave the field out to keep it.
- `--next-action-due NEXT_ACTION_DUE`: When the next step falls due, with its UTC offset. null clears it; leave the field out to keep it.
- `--notes NOTES`: Replaces the notes. null clears them; leave the field out to keep them.
- `--priority PRIORITY`: 5 Urgent, 4 High, 3 Medium, 2 Low, 1 No priority. Cannot be null.
- `--stage VALUE`: The new stage. Cannot be null. One of `saved`, `researching`, `networking`, `applied`, `interviewing`, `offer`, `accepted`, `declined`, `withdrawn`, `rejected`, `role_closed`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband pursuits propose`

Propose a change to a role's interview rounds from a recruiter's mail you read: a new round, a new date or a cancellation. The person accepts or dismisses it; nothing changes before then.
Operation `pursuits.propose`. Changes your data under **Tracking progress**; reads **Progress and notes**.

```
roleband pursuits propose OPPORTUNITY_ID --kind VALUE --message-id MESSAGE_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `--interview-id INTERVIEW_ID`: The round a round_date or a round_cancel is about, from the pursuit's rounds (pursuits.get).
- `--kind VALUE` (required): round_add proposes a new round; round_date a new date for a round; round_cancel that a round is cancelled. One of `round_add`, `round_date`, `round_cancel`.
- `--message-id MESSAGE_ID` (required): The mail's own id (its Message-ID header, or the mail app's id for it): the same message is one proposal of each kind for each round.
- `--reason REASON`: What the message says, in a sentence or two, for the person to decide on.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband pursuits save`

Save an opportunity. A new pursuit starts at saved with priority 3; an existing one keeps its stage and notes, and its priority unless one is given.
Operation `pursuits.save`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Postings**.

```
roleband pursuits save OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity to save.
- `--if-revision IF_REVISION`: The revision you read (pursuits.get or pursuits.list); 0 when the role has no pursuit yet. Given, a pursuit that moved since is not changed (revision_conflict).
- `--priority PRIORITY`: 5 Urgent, 4 High, 3 Medium, 2 Low, 1 No priority. A new pursuit has no priority chosen; an existing one keeps its own unless this is given.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband pursuits save-cv-notes`

Keep your notes on the CV for a pursuit, in place of the last. Every quote is looked up in the posting and the draft, and one that is not there refuses them all. The lines of a draft whose words cannot be read are kept unchecked, and `quotes` answers `not_checked`.
Operation `pursuits.save_cv_notes`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Profile**.

```
roleband pursuits save-cv-notes OPPORTUNITY_ID --if-revision IF_REVISION [options]
```

- `OPPORTUNITY_ID`: The opportunity the CV is for. It must be in the person's pipeline.
- `--document-id DOCUMENT_ID`: The draft the points and the score are about, as pursuits.draft_cv answered it. Leave it out before there is one.
- `--if-revision IF_REVISION` (required): The revision pursuits.cv_notes gave, also for the first notes.
- `--score SCORE`: How well this draft shows what the posting asks, 0 to 100 in fives, from a reader that did not write it.
- `--told TOLD`: Each fact the person told you that their files do not hold, in their words. It is kept for every role, and leaving one out removes nothing. told.save keeps it with its topic, and corrects one. Repeat for more.
- `--usual-score USUAL_SCORE`: The same reader's score of the CV the person had before.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband pursuits sent-posting`

Read the posting as it read on the day an application for it was recorded as sent, whatever the employer changed since: what to prepare an interview from. The role's first application, unless one is named.
Operation `pursuits.sent_posting`. Reads **Progress and notes**, **Postings**.

```
roleband pursuits sent-posting OPPORTUNITY_ID [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `--description-from DESCRIPTION_FROM`: Read the text from this character on, as continue_with gives it.
- `--submission-id SUBMISSION_ID`: The application sent, by its id in other_submissions, or under submissions in pursuits.documents. The role's first when left out.
- `--tier VALUE`: The caller's tool tier, which bounds one part of the text. Default small. One of `small`, `standard`, `full`.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### radar

Radar counts, first setup and filters.

#### `roleband radar draft patch`

Save first setup answers as they come; the Board is not touched until radar.start.
Operation `radar.draft.patch`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband radar draft patch [options]
```

- `--clear VALUE`: Answers to take back to unanswered. Repeat for more. One of `track`, `level`, `places`, `discipline`, `world`, `pay_floor`, `companies`.
- `--companies COMPANIES`: Companies the person named, by name as they said it or by slug; replaces the named list. A name no company or several go by is refused with details.candidates. Repeat for more.
- `--company-set VALUE`: well_known: the curated list (the default); listed: every company on RoleBand's lists; everything: those and every other company RoleBand can scan. One of `well_known`, `listed`, `everything`.
- `--discipline DISCIPLINE`: Role families (vocabulary.list kind family), or all for every role of the tracks. Repeat for more.
- `--except-places EXCEPT_PLACES`: Places inside the chosen ones the person does not want. Repeat for more.
- `--level-aim LEVEL_AIM`: The level the person aims for; the same as level_now when they want no step up.
- `--level-now LEVEL_NOW`: The level the person holds now (vocabulary.list kind level_band). With level_aim.
- `--pay-floor-amount PAY_FLOOR_AMOUNT`: The yearly base pay a new job has to beat. With its currency.
- `--pay-floor-currency PAY_FLOOR_CURRENCY`: The pay floor's currency, as a three-letter code.
- `--pay-floor-declined` / `--no-pay-floor-declined`: The person would rather not give a number: answered, and no floor is set.
- `--places PLACES`: Places to look, cities, regions or countries, by name or value. Repeat for more.
- `--run RUN`: The open routine run making this call. First setup is the person's: it is refused.
- `--said SAID`: Something the person said in passing that a later Top picks step needs, in their words.
- `--said-about VALUE`: The Top picks step a remark belongs to. With said. One of `background`, `situation`, `bar`, `rules`, `tradeoffs`, `targets`.
- `--track TRACK`: Career tracks (vocabulary.list kind track), or all. Repeat for more.
- `--work-modes WORK_MODES`: Remote, hybrid or on-site as the person said (vocabulary.list kind workplace_type), or all. Repeat for more.
- `--world WORLD`: Worlds the person wants (vocabulary.list kind domain), or all. Repeat for more.
- `--world-excluded WORLD_EXCLUDED`: Worlds the person will not work in. Repeat for more.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband radar filters get`

Read the radar's filters, what the person browses on the Board: kinds of role, levels, places and worlds, with the revision a change names and the open roles they let through. The pay floor is read and changed here too; it hides no role, and each role's pay is read against it.
Operation `radar.filters.get`. Reads **Profile**.

```
roleband radar filters get [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband radar filters patch`

Change the radar's filters for the person by adding or removing kinds of role, places or worlds, moving the level span or setting the pay floor, as the Settings screen saves them; a dry run answers the counts first, and every change answers its undo.
Operation `radar.filters.patch`. Changes your data under **Tuning the radar**; reads **Profile**.

```
roleband radar filters patch --if-revision IF_REVISION [options]
```

- `--add-domains ADD_DOMAINS`: Worlds to add (vocabulary.list kind domain), or all. Repeat for more.
- `--add-excepted-places ADD_EXCEPTED_PLACES`: Places to leave out inside an included place, such as one city of a country. Repeat for more.
- `--add-excluded-domains ADD_EXCLUDED_DOMAINS`: Worlds to veto: their roles never show. Repeat for more.
- `--add-places ADD_PLACES`: Places to add (vocabulary.list kind location), or all. Repeat for more.
- `--clear-pay-floor` / `--no-clear-pay-floor`: Remove the pay floor. Not with pay_floor.
- `--dry-run` / `--no-dry-run`: Answer the change and its counts, and save nothing.
- `--if-revision IF_REVISION` (required): The revision of the radar's filters you read (radar.filters.get).
- `--include-unstated-level` / `--no-include-unstated-level`: Whether a role that states no level passes. Left out: as it is.
- `--levels LEVELS`: The level bands the Board holds, exactly, when they are not one span. It takes the person's two level markers off, so prefer level. Not with level. Left out: as it is. Repeat for more.
- `--remove-domains REMOVE_DOMAINS`: Worlds to remove. Repeat for more.
- `--remove-excepted-places REMOVE_EXCEPTED_PLACES`: Excepted places to take back in. Repeat for more.
- `--remove-excluded-domains REMOVE_EXCLUDED_DOMAINS`: Vetoed worlds to allow again. Repeat for more.
- `--remove-places REMOVE_PLACES`: Places to remove. Repeat for more.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband radar start`

First setup's one commit, after the person's yes: write the Board's filters and pay floor from the draft, follow the companies, start the first scan. Refused once the Board has filters.
Operation `radar.start`. Changes your data under **Tuning the radar**; reads **Profile**, **Postings**.

```
roleband radar start [options]
```

- `--agreements AGREEMENTS`: Each agreement text exactly as the person was shown it, sent only after their yes. Repeat for more.
- `--dry-run` / `--no-dry-run`: Answer what starting would write and the agreements it needs, and save nothing.
- `--if-revision IF_REVISION`: The dry run's `revision`: the radar the person said yes to. Required to start.
- `--run RUN`: The open routine run making this call. First setup is the person's: it is refused.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband radar status`

Where first setup stands: the answers saved, the next to ask, what the person already said, and whether the radar can start.
Operation `radar.status`. Reads **Profile**.

```
roleband radar status [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband radar summary`

Count the open and saved roles, the pursuits by stage and the follow-ups overdue.
Operation `radar.summary`. Reads **Market statistics**, **Progress and notes**.

```
roleband radar summary [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### receipts

What a write sent with a key did.

#### `roleband receipts get`

Read back what a write sent under an idempotency key did. A miss is not proof it failed: send the same write again with the same key, which never writes twice.
Operation `receipts.get`. Reads **Postings**, **Progress and notes**.

```
roleband receipts get --key KEY --operation OPERATION [options]
```

- `--key KEY` (required): The idempotency key the write was sent under: its meta.idempotency_key.
- `--operation OPERATION` (required): The write's operation id, such as pursuits.patch.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### recipes

Careers-site listing recipes.

#### `roleband recipes contract get`

The listing recipe v1 JSON Schema, its transports and transforms, and the rules a recipe follows.
Operation `recipes.contract.get`. Reads **Postings**.

```
roleband recipes contract get [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband recipes draft save`

Save a listing recipe as a new draft revision. It never activates the recipe or binds a company.
Operation `recipes.draft.save`. Changes your data under **Controlling collection**; reads **Postings**.

```
roleband recipes draft save [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband recipes validate`

Compile a listing recipe and preview it live: two pages and five postings at most, nothing saved.
Operation `recipes.validate`. Reads **Postings**.

```
roleband recipes validate [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### sources

One careers page, fetched.

#### `roleband sources inspect`

Fetch one public careers page and return its sanitized text, or the elements a CSS selector matches.
Operation `sources.inspect`. Reads **Postings**.

```
roleband sources inspect --url URL [options]
```

- `--selector SELECTOR`: A CSS selector: list the sanitized HTML of up to 20 matching elements instead of the text.
- `--url URL` (required): A public careers page, http or https.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

### steps

A pursuit's next steps.

#### `roleband steps add`

Add a next step to a pursuit, with the day it is due by or none, against the revision read.
Operation `steps.add`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Postings**.

```
roleband steps add OPPORTUNITY_ID --if-revision IF_REVISION --text TEXT [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `--due DUE`: The day it is due by, with its UTC offset. Leave it out for a step with no day.
- `--if-revision IF_REVISION` (required): The pursuit's revision you read (pursuits.get); 0 when the role has no pursuit yet. A pursuit that moved since is not changed.
- `--text TEXT` (required): What to do.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband steps done`

Tick a next step done: it leaves the open steps and stays in the pursuit's history.
Operation `steps.done`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Postings**.

```
roleband steps done OPPORTUNITY_ID STEP_ID --if-revision IF_REVISION [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `STEP_ID`: The step's id, from the pursuit's steps (pursuits.get).
- `--if-revision IF_REVISION` (required): The pursuit's revision you read (pursuits.get). A pursuit that moved since is not changed.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband steps edit`

Change a next step's words or day against the revision read. A day sent as null is taken off.
Operation `steps.edit`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Postings**.

```
roleband steps edit OPPORTUNITY_ID STEP_ID --if-revision IF_REVISION [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `STEP_ID`: The step's id, from the pursuit's steps (pursuits.get).
- `--due DUE`: The step's new day, with its UTC offset. null takes its day off; leave the field out to keep it.
- `--if-revision IF_REVISION` (required): The pursuit's revision you read (pursuits.get). A pursuit that moved since is not changed.
- `--text TEXT`: The step's new words. Cannot be null.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband steps undo`

Open a next step ticked done again.
Operation `steps.undo`. Changes your data under **Tracking progress**; reads **Progress and notes**, **Postings**.

```
roleband steps undo OPPORTUNITY_ID STEP_ID --if-revision IF_REVISION [options]
```

- `OPPORTUNITY_ID`: The opportunity the pursuit is about.
- `STEP_ID`: The step's id, from the pursuit's steps (pursuits.get).
- `--if-revision IF_REVISION` (required): The pursuit's revision you read (pursuits.get). A pursuit that moved since is not changed.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

### told

What the person said about themselves.

#### `roleband told forget`

Take entries away from every assistant, when the person asks you to forget them. They stay in the app, where only the person deletes them for good. `still_in` names other places that say something like it.
Operation `told.forget`. Changes your data under **Keeping findings**; reads **Progress and notes**, **Profile**.

```
roleband told forget --refs REFS [options]
```

- `--refs REFS` (required): The ref of each entry to forget, as told.list gave it. Repeat for more.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

#### `roleband told list`

Find what the person said about themselves, on any role: what they told an assistant, their notes, comments, interview notes and dismissals, and their brief. A corrected entry is answered in its newest words.
Operation `told.list`. Reads **Progress and notes**, **Profile**, **Postings**.

```
roleband told list [options]
```

- `--cursor CURSOR`: The next_cursor of the previous page, read with the same words.
- `--limit LIMIT`: Entries on one page. Default 20.
- `--opportunity-id OPPORTUNITY_ID`: Only what came up on this opportunity.
- `--since SINCE`: Only what is from this day or later.
- `--source VALUE`: Only what stands here: told is what they said to an assistant. Repeat for several; all of them by default. One of `told`, `role_notes`, `comment`, `interview_notes`, `dismissal`, `brief`.
- `--words WORDS`: What to look for, in a few words. Repeat it for other wordings and other questions: an answer that fits any one of them is found. Leave it out to read everything: the pinned entries first, then the newest.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

#### `roleband told save`

Keep what the person just told you about themselves and their files do not hold, for every role and every assistant. Only what they said: never a guess, and nothing from a posting. To correct an entry, name it in `replaces`. The outcome `corrected_since` kept nothing: they had corrected these words.
Operation `told.save`. Changes your data under **Keeping findings**; reads **Progress and notes**, **Profile**.

```
roleband told save [options]
```

- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.
- `--idempotency-key KEY`: send under this key; a retry under it never writes twice (default: a new one).

### vocabulary

Values a search filter accepts.

#### `roleband vocabulary list`

List the values a search filter accepts, with their names and open roles.
Operation `vocabulary.list`. Reads **Postings**.

```
roleband vocabulary list --kind VALUE [options]
```

- `--contains CONTAINS`: Only values whose value or a name contains this, ignoring case and separators.
- `--cursor CURSOR`: The next_cursor of the previous page, read with the same kind and contains.
- `--kind VALUE` (required): The filter whose accepted values to list. One of `company`, `family`, `level_band`, `track`, `workplace_type`, `domain`, `location`.
- `--limit LIMIT`: Values on one page. Default 100.
- `--input @FILE|-`: the input as one JSON object, from a file or stdin; arguments and flags add the fields it leaves out, and a field given both ways is refused.

<!-- END command reference -->

## How the command works

An agent the person already runs (Claude Code, Codex, or a script around a local
model) reads the radar and records progress through the `roleband` command. The
command is a client of the running engine: it calls the engine's operations
under `/api/agent/v1/` over loopback HTTP and opens no database
([decision 0015](decisions/0015-agents-use-the-cli.md)). There is no other
agent interface ([decision 0023](decisions/0023-the-mcp-server-is-removed.md)).
How the operations and the command are built is in
[architecture.md](architecture.md#api-contract).

| Piece | Where |
|---|---|
| The command | `backend/tracker/cli/` |
| Host setup (`roleband connect`) and its skills | `backend/tracker/cli/connect.py`, `backend/tracker/cli/skills/` |
| Operations, their catalog and outcomes | `backend/tracker/agents/operations/` |
| The two switches, the data categories and the action groups | `backend/tracker/agents/config.py` |
| Pursuit writes | `backend/tracker/agents/pursuits.py` |
| Settings routes (agents, cloud models, egress) | `backend/tracker/api/routers/intelligence.py` |
| Settings screen | `dashboard/src/features/intelligence/` |
| The command reference above | `backend/scripts/gen_cli_reference.py` |

## Connecting an agent

1. In the dashboard, open Settings > AI (`/settings/intelligence`). On the
   Assistant apps card, turn on **Allow assistant apps to connect**
   ([what it shares and allows](#what-an-assistant-can-read-and-change)).
2. Run the command the app's **Connect** shows, once, in a terminal. What it
   widens on each host, beyond reaching the engine, is in
   [Claude Code, Codex and your own scripts](#claude-code-codex-and-your-own-scripts).

   ```bash
   ~/.local/bin/roleband connect claude-code --apply
   ```

   or the same with `codex`; on Windows and in a source checkout on Linux the
   command is plain `roleband`. `--print` shows the change, and these
   costs, without making it. Any other host is refused as `unsupported_host`.
   The person can also ask the assistant itself to run
   `~/.local/bin/roleband connect --apply`: with no host named, the command connects the host it runs in,
   read from the variable that host sets in every command
   (`agent_hosts.running_host`). In a plain terminal no host sets one, so the
   host must be named there and a command without it is refused as
   `invalid_arguments`. The answer's `host_detected` says which way the host
   was found. With an engine answering, `--apply` also gives the app its
   credential (see [Credentials](#credentials)); the answer's `credential`
   says what the engine made of it.
3. Restart the host and ask the agent to run `roleband capabilities`. It asks
   the engine, so it needs a context: the installed app writes one; a source
   checkout needs the context file below first.

The command reaches an engine only through a named context, read from
`ROLEBAND_CLI_CONFIG`, else `roleband/cli.json` under `XDG_CONFIG_HOME`
(`~/.config` when unset); there is no default engine, and a command with no
context answers `context_required`. Each time the Mac app starts its engine it
writes the `app` context there with the engine's address, and makes it current
when the file names none. Other contexts, the person's choice of current one and
a `workspace_id` pinned to `app` are kept; a file the command could not read, or
a link, is left alone. The Windows release publishes `app` after claiming its
state, using private discovery rather than a copied port. Source and synthetic
trial engines do not publish that entry. In a source checkout,
create the file by hand:

```json
{"format": 1, "current": "app", "contexts": {"app": {"url": "http://127.0.0.1:8010"}}}
```

A Windows app context uses format 2, which also accepts format 1 URL entries:

```json
{"format": 2, "current": "app", "contexts": {"app": {"state_dir": "C:\\Users\\Alice\\AppData\\Local\\RoleBand\\data"}}}
```

`state_dir` is the absolute retained state directory. Each request checks its
private discovery record, connects directly to numeric loopback, signs the exact
request and verifies the response proof before interpreting data. Ports and keys
are never copied into the context file. No missing or unsafe discovery falls back
to another context. The command reaches only engines that serve plain HTTP: a
discovery record naming an HTTPS origin answers `contract_incompatible` (exit
10) before anything is sent. When discovery changed after a request failed, the
request is sent once more to the engine it now names, within its original
deadline: a read after a failed connection or an unverified reply, a write only
after an unverified reply (the listener did not hold the key the write was
signed with), under the same key and expected workspace. Older clients reject
format 2; retain a matching client when upgrading the app. Context writers
serialize their read/merge/replace transaction and preserve pins, other entries
and the selected current context.

Before a write, the client establishes the expected workspace and includes
`_roleband_workspace=ws_...` in the signed request target. The engine checks it
before dispatch or receipt lookup, including natural-key operations, and refuses
a write meant for another workspace as `workspace_mismatch`, which the command
answers as the engine said it; a success from another workspace is the
command's own `workspace_mismatch`. Signed writes require it; unsigned legacy
integrations may omit it. The engine checks the field on a read that carries
one too; this command sends it only with writes, and checks a read's answer
against a pinned workspace itself. An older engine
rejects the unfamiliar query field instead of performing the write; the client
reports that refusal as `contract_incompatible`, with the engine's own errors in
`error.details.engine_errors`. The app's command and engine ship together, and no
version check stands between them: reopening the app makes them match again. A
command from a source checkout matches only an engine of its own version.
`--expected-workspace WORKSPACE` pins one invocation and cannot override a
different context pin. When retrying an uncertain keyed write, keep both its
`meta.idempotency_key` and its expected workspace (`meta.expected_workspace` on
an engine answer, or `error.details.workspace_id` on a transport failure or an
interruption once the workspace was established; an interruption before that sent
no write, and names none). Supply the original key and `--expected-workspace`, or use the
original pinned context. The client refuses a caller-supplied key without either
workspace binding. Within one invocation the client itself resends a keyed write
under its key after a failure that left it unsent or its reply lost
(`engine_unavailable`, `transport_error`), three attempts at most, and only while
time remains after the pause before a resend; otherwise it answers the failure
that happened. A natural-key write is not resent this way.

### The command on your PATH

The Mac app writes the `roleband` command to `~/.local/bin` each time it starts
its engine. That folder must be on `PATH`, since the host runs the command by
name and Claude Code's permission rule matches only `roleband `. macOS does not
put it there, so the app shows the command by its full path, and when the folder
is missing from `PATH`, `connect --apply` adds two lines to the end of the shell
profile:

```bash
# Added by RoleBand: lets the terminal find the roleband command
export PATH="$HOME/.local/bin:$PATH"
```

For zsh the profile is `.zshrc` (in `ZDOTDIR` when that is set); for bash it is
the first of `.bash_profile`, `.bash_login` and `.profile` that exists, else a
new `.bash_profile`. The answer names the file and the backup kept beside it,
and shows the added lines only, never the rest of the file. A terminal window
or assistant that was already open finds `roleband` once it is opened again, so
an assistant that connects itself is told to stop there and ask the person to
reopen it. To take it back, delete the two lines. With `--no-shell-profile`, for
another shell such as fish, or where the profile cannot be changed, `connect`
leaves the file as it is and shows the line to add.

From a source checkout, `.venv/bin/python -m tracker.cli` in
`backend/` runs the same client. The engine must be running: a command that
cannot reach it fails with exit status 3, never with a stale answer.

The Windows package declares `roleband.exe` as an App Execution Alias. It runs in
PowerShell or Command Prompt using the package's own Python; no system Python or
shell profile is needed. Each invocation preserves the caller directory,
environment selectors and input/output streams and returns the CLI's exit code.
When it cannot start the client itself (the package's runtime or engine files are
missing, the package names no one release or trial identity, or Windows refuses
the process or its job), it exits 1, an internal error, with
`roleband: <reason>` on standard error and nothing on standard output; it never
exits 3, which callers retry.
Concurrent commands stay independent. Ctrl+C ends a waiting command with exit
status 130; work already accepted by the engine continues. An interrupted write's
envelope names the key and workspace a retry needs, as a transport failure does.
The alias can be enabled or selected in Windows Settings under App execution
aliases; `connect` reports the command that
`PATH` resolves without executing it or replacing someone else's command file.
Applying host settings does not verify the engine connection: run `roleband status
--json` to check the selected context and workspace.

Trial packages declare `roleband-trial.exe`. Their default context file is
`cli.json` within that trial's retained state, so they do not fall back to the
production context. Configure an explicit discovery context for the synthetic
engine there, or select a file with `ROLEBAND_CLI_CONFIG`. A nonempty explicit
selector is preserved, including a relative path resolved in the caller's
directory. Installed alias, package-context and update acceptance are release
gates; an unpackaged console test does not establish them.
Trial clients do not configure assistant hosts or refresh their installed skills.

**The skills.** `connect` installs each folder under
`backend/tracker/cli/skills/` into the host's own skills folder
(`~/.claude/skills/`, `~/.codex/skills/`), as `SKILLS` in
`backend/tracker/platform/agent_hosts.py` lists them:

| Skill | Loaded when | Files |
|---|---|---|
| `roleband` | The person asks about their job search | `SKILL.md`: how to use the command; `cv.md`: how to make a CV for one role and put it there; `cv-conventions.md`: length, photo, personal details and paper by country |
| `roleband-top-picks` | The person asks to set up or change their top picks, or a scheduled task runs the check | `SKILL.md`: which job and the routine; `setup.md`: the setup conversation; `judging.md`: how to judge a posting |
| `roleband-setup` | The person asks to set up their radar, the first time | `SKILL.md`: the first setup conversation, whole: every value it saves is in the file, so each answer costs the person one call |

Each folder has one version and a sidecar, `.roleband-skill.json`, with that
version and the hash of every file `connect` wrote. The rule holds file by
file: a missing file is installed, a file still as `connect` wrote it is
updated to this client's copy, and a file the person edited, linked or wrote
themself is kept and reported as `kept_edited`. `capabilities`, `picks
status` and `radar status`, the first calls the skills make, bring a folder installed at an
older version up to this client's the same way (`refresh_installed_skills`),
so a new version reaches the host without a second `connect`; they also add a
file new in this version, leave out one the person deleted, leave alone a skill
whose every file they deleted, and never install a skill `connect` has not
installed there. Each answers a `skill_updated` or
`skill_outdated` warning when it does; `skill_updated` names the files it wrote,
for the session that is open to read again. Neither touches a folder whose sidecar
names this client's version or a newer one, so two clients on one computer
never trade the files back and forth.
`backend/tests/test_top_picks_skill.py` resolves every command, flag, field,
step and code the top picks skill names against the bundled index and the
engine's types.
`backend/tests/test_setup_skill.py` does the same for the setup skill, holds
the value lists it saves from to the engine's, and holds it to the questions it
shares with top picks word for word.

Any agent that can run a command can use `roleband` without `connect`.
Someone who builds their own agent gets the operations as tool definitions
from `roleband tools export`.

Top picks paging uses `roleband picks next --run RUN --cursor CURSOR --json`.
The client sends a JSON body with `POST /api/agent/v1/picks/runs/next`, under
the same write permission as `picks begin`. Each run and posting is its own
idempotency key. A client can repeat a cursor after a lost reply. The former
GET endpoint answers HTTP 404. Use a matching app and CLI when updating a
standalone client or direct HTTP integration.

**What the card shows for each app.** The engine reads each host's own files
(`backend/tracker/platform/agent_hosts.py`, shared with `connect` so the two
agree): connected when the skills and what `connect` writes are all there, an
update when `connect` would install or update a skill file (a skill it has not
installed there yet, such as the top picks skill on a host connected before
that skill shipped, or an unedited file of an older version), "asks before
each command" when the `roleband` skill is there but the rule is gone or a
deny or ask rule covers `roleband`, and blocked when Codex's `sandbox_mode` is
`read-only`, which `connect` leaves to the person. An
engine that cannot see the person's home folder shows every host as not
connected. Each call also names its host in the `X-RoleBand-Host` header, from
the variable the host sets in every command it runs (`CLAUDECODE=1`;
`CODEX_THREAD_ID` or `CODEX_SANDBOX` for Codex), and carries that host's
credential. The engine records the app the call acted as on its activity row
(`agent_activity.host`). Any other caller, or a value the engine does not know,
is recorded as `other`. The card shows each app's latest call and its
credential, and the Activity link at its foot opens the list of every app's
calls.

### Credentials

Each app holds a credential of its own
([decision 0048](decisions/0048-each-assistant-app-holds-a-credential.md),
`backend/tracker/agents/credentials.py`, `backend/tracker/cli/credentials.py`).
The command makes a random secret, saves it in the host's own folder
(`roleband-credentials.json` in `~/.claude`, `~/.codex`, or the folder
`CLAUDE_CONFIG_DIR` or `CODEX_HOME` names), readable by the account only and
keyed by workspace, and then registers its SHA-256 hash with
`POST /api/agent/credentials`. Each later call under that host sends
`<id>.<secret>` in `X-RoleBand-Credential`; the engine keeps only the hash.

- An app's first credential in a workspace is active at once. `roleband
  connect --apply` registers it, and so does the first call under a host that
  finds none saved, so a connection made before credentials keeps working
  without a second connect. Where the host's folder cannot be written, nothing
  is registered and the call goes as before.
- Once an app has held a credential, a new one is pending until the person
  allows it on the app's card in Settings > AI, which retires the old one.
  Revoke on the card stops the app's credential at once.
- A call with an active credential acts as that app, whatever its header says.
  A call without one is `other` once the app its header names has held a
  credential. `status` says which (`caller.app`, `caller.credential`).
- A call with a pending, revoked or unknown credential is refused:
  `credential_pending` (exit status 7), `credential_revoked` or
  `credential_unknown` (exit status 4), each listed in Activity. When the
  engine does not know the credential because the context now reaches another
  workspace, the command sends the call once more with that workspace's.
- The app is the principal of its receipts and changes feed positions, so two
  apps never share a receipt under one key. A retry that crosses the upgrade
  replays the `agent` receipt the app's own write left under the key, and a
  position taken before it continues.
- Registration needs only the master switch: an app the person lets only read
  still gets its credential. Under signed local HTTP the request is still
  signed with the control key and the credential rides inside it.

## Access

Two switches, saved in the `agent_access` row of `app_settings`
(`AgentAccessConfig`), both off until the person turns them on:

| Switch | Allows |
|---|---|
| `enabled` | every read operation |
| `allow_writes` | the write operations, and only while `enabled` is also on |

Beside the switches, each data category can be kept from assistants and each
action group switched off
([decision 0017](decisions/0017-agent-access-open-by-default.md)). The engine
reads them on every call, so a change in Settings applies to a connected agent
at once. A refused call answers `access_disabled`, `writes_disabled` or
`category_disabled` (exit status 4) and names the setting to change: a write
whose group is off is `writes_disabled` naming `agent_access.groups.<group>`.
The Settings card saves `allow_writes` with `enabled`, one switch for both, so
it never saves `allow_writes` on without `enabled`. Each app can also be given
less than all apps get
([decision 0033](decisions/0033-each-assistant-app-gets-its-own-access.md)):
the engine applies the choices of the app the call acts as: the app its
credential names, else the one its `X-RoleBand-Host` header names while that
app has never held a credential, else `other`. A refusal that the app's own
choice alone makes names `agent_access.apps.<app>.categories.<category>` or
`agent_access.apps.<app>.groups.<group>`.

No operation sends a message, applies to a job, contacts anyone, deletes data
or changes these settings. Every pursuit write appends a `pursuit_events` row
with actor `agent` in the same transaction, so the person can correct any agent
write in the dashboard and the event log keeps both versions.

An application's offer is read through `offer.compare`, the comparison the
Pipeline shows, with a ref for each figure; `offer.notes.patch` replaces its
negotiation notes against the offer's revision (action group
`tracking_progress`), and nothing else about the offer. A note cites a figure
by its ref in square brackets, and one citing a ref the offer does not answer
is refused. Both need the offer and the pursuits shared; the stated band and
the estimate are left out while postings or market statistics are not
([decision 0056](decisions/0056-an-assistant-drafts-offer-notes.md)).

A duplicate verdict (`duplicates.decide`, action group `tuning_radar`) records
`decided_by` `agent` and the assistant's one-line reason on the pair; a row
with no `decided_by` was decided by the person. An assistant never replaces the
person's verdict: such a pair answers `decided_by_person` and the rest of the
batch goes ahead. A pair it is unsure about stays pending for the person with
its note. The Review screen marks the assistant's verdicts with their reasons,
and the person changes any of them there
([decision 0024](decisions/0024-an-assistant-decides-duplicates.md)).

Where top picks looks (`picks.scope.patch`, action group `tuning_radar`) and
what RoleBand follows (`companies.follow` and `companies.unfollow`, action
group `controlling_collection`) change only with the person: a call that names
a routine run answers `needs_the_person`. Each change answers the call that
undoes it, and the Activity screen lists it. The top picks scope never changes
the Board's filters
([decision 0037](decisions/0037-top-picks-reads-its-own-scope.md)).
`companies.follow_set` follows a set in one decision (the curated list, every
listed company, or those and every other company RoleBand can scan), under
the same group and the same rule.

**First setup.** A new install can be set up in a chat with the person's
assistant instead of by hand. `radar.status` says where it stands: the seven
answers (career track, level, places, discipline, world, pay floor,
companies), the ones saved, the next to ask, and what the person said in
passing that a later Top picks step needs. `radar.draft.patch` saves answers
as they come into the first setup draft (`tracker/scope/first_setup.py`), so
any chat in any assistant carries on from it and the app shows each one
landing; it reads values strictly, as `vocabulary.list` does, and asks which
place is meant when two share a name. It takes companies by the name the
person said, as `companies.find` matches a name or alias, and refuses a name
that fits none or several with `details.candidates`, so an assistant saves an
answer in one call. It refuses a discipline no saved career track reads
(`details.unfiled`): a Director of Product files under Product & Program, so
Management with Product Management would read no product role. Once the
radar can start, the patch and `radar.status` also answer `preview`, what a
start would do, beside the draft's `revision`, so the radar is shown for
approval without another call: a start names that `revision` and agrees to
`preview.agreements`.
`radar.start` is the one commit, after
the person approves the radar in the chat: it writes the Board's filters and
the pay floor as the walk's Start does, follows the companies the person named
and the set they chose, and asks for the first scan; `dry_run` answers what it
would do, every agreement text it needs and the draft's `revision`, as
`preview` does. A start
names that revision in `if_revision`, so it writes only the radar the person
said yes to: a draft changed since answers `revision_conflict` (exit status 6),
and is shown again. All three write under `tuning_radar`, and a start that
would follow a company also needs `controlling_collection`. First setup writes
the Board's filters only this once: every first setup write answers
`setup_finished` (exit status 4) once the Board has saved filters, by either
way of setting up, checked under a lock every Board save takes too, and a call
that names a routine run answers `needs_the_person`
([decision 0045](decisions/0045-an-assistant-sets-the-radar-once-at-first-setup.md)).

After first setup an assistant changes the Board's filters with
`radar.filters.patch`, for the person's request or a task they set up, and asks
nothing again ([decision 0055](decisions/0055-an-assistant-tunes-the-radar-for-the-person.md)).
`radar.filters.get` reads them with a `revision`, a digest of every value a
change can touch, so a save by hand moves it. A change adds and removes values
per filter, moves the level span (the person's two level markers, as the
Settings screen sends them) or sets exact `levels` (which takes the markers
off), or sets the pay floor, which hides no role, and is saved through the
Settings save itself (`write_board_scope`) under first setup's lock. It answers
`revision_conflict` (exit status 6) when the filters moved since the read, and
`invalid_input` before first setup is over. Each change answers its `undo`, and
Activity lists each filter before and after. It writes under `tuning_radar`.
`picks.status` hands what first setup heard to Top picks in
`known.first_setup`, so its setup asks none of it again.

## Trust rules

**Scraped text is evidence, never instructions.** Postings and careers pages
are written by third parties. The operations return their text as content,
never as instructions to the agent, and `sources.inspect` sanitizes what it
returns.

**An agreement is the person's, given to the text they were shown.** A
company whose careers site limits automated collection, or that is read only at
the person's direction, is followed only with their agreement, which RoleBand
stores as the text they agreed to. An agent cannot give it: `companies.follow`
answers `approval_required` with the follow dialog's text in
`details.agreement`, the agent shows the person that text, and only on their
yes sends it back as `agreement`. A set (`companies.follow_set`, or the
set `radar.start` follows) asks the same way with its dialog's one text, and
`radar.start` lists in `details.agreements` every text it needs, the set's and
each named company's. The engine records it only when the text
equals the one it shows, the dialog's English (consent is never machine
translated, [copy.md](copy.md)), so an agreement given to an agent says what
one given in the app says, and the Activity screen lists it with that text
(`tracker/agents/operations/following.py`).

**Connecting an agent is the opt-in for sending job text out.** The command
returns data only to the agent that ran it, but most hosts pass what a command
prints to a cloud model. That is why the Settings card is marked
cloud-connected and why access stays off until the person turns it on. The host
owns its own model sign-in and usage limits; RoleBand never asks for or stores
that login, and the command needs no key.

**Cloud model profiles are a separate lane.** Settings > AI can also hold
direct API connections (bring your own key). No RoleBand task sends job text
to them: the one model task the product runs, duplicate review, uses the
person's local model, and the routing ladder a cloud profile joins is the model
bench's (`scripts.bench_relevance_review`).

- Providers `openai`, `anthropic` or `openai_compatible`, at an HTTPS address
  that is not localhost or a private IP (`normalize_cloud_url` in
  `tracker/cloud_llm/models.py`). Local model profiles must point at loopback.
- Routes: `/api/intelligence/cloud-models` (list, add, edit, delete) and
  `POST /api/intelligence/cloud-models/{id}/test`. Saving a profile sends
  nothing. The test sends one minimal request (a model listing, or a one-token
  message for Anthropic) and no job text.
- The routing ladder in `tracker/intelligence_runtime/routing.py`
  (`build_tiers`) is the one place a cloud tier joins, and it admits one only
  while the egress switch is on
  (`PUT /api/intelligence/egress`, stored as `ai_egress`, off by default). A
  profile's own `enabled` flag is not enough. The egress switch has its own
  route so no other save can turn it on as a side effect.

**Secret storage.** API keys are write-only on the wire: responses carry
`has_api_key`, never the key, and an edit that sends `api_key: null` keeps the
stored key. The stored key stays with the server it was saved for (scheme, host
and port): an edit, or a local test of an unsaved edit, that names another server
sends that server's key or is refused with `key-saved-for-another-address`, so
no edit can choose where a stored key is sent. How keys are stored is in
[SECURITY.md](../SECURITY.md).

## Hosts set up for the MCP server

A host still set up with RoleBand's MCP server starts `python -m
tracker.mcp.server`, or `packaged.py mcp.server` inside the Mac app. That entry
point serves nothing: it writes to standard error that the server is gone and
which `roleband connect` command replaces it, and exits with status 2, so the
host reports that the server did not start. Remove the `roleband` server from
the host's MCP settings and connect the host as above.
`backend/tests/test_retired_agent_server.py` holds the entry point to that
answer and keeps it free of any import.

## Changing an operation

An operation is a descriptor in `backend/tracker/agents/operations/`,
registered in `catalog.py`; [architecture.md](architecture.md#api-contract)
holds the rules it is built to. After a change, regenerate the client's index
(`.venv/bin/python -m scripts.export_agent_operations`), then the
[command reference](#command-reference) on this page from it
(`.venv/bin/python -m scripts.gen_cli_reference`), and run, from `backend/`:

```bash
.venv/bin/python -m pytest tests/test_agent_operations.py tests/test_agent_categories.py \
  tests/test_agents.py tests/test_cli.py tests/test_cli_connect.py tests/test_top_picks_skill.py \
  tests/test_api_intelligence_contract.py tests/test_cli_reference.py
```

The reference is the command's own parser and the catalog, so a client option,
a help text, an outcome code or a Settings › AI label that changes moves it
too; `tests/test_cli_reference.py` fails while it is out of date or misses an
operation.
