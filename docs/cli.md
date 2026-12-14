# The `roleband` command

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

## Connecting an agent

1. In the dashboard, open Settings > AI (`/settings/intelligence`). On the
   Assistant apps card, turn on **Allow assistant apps to connect**. That one
   switch shares every data category and allows every kind of change; the
   gear beside it holds any of them back from all apps, and the gear on an
   app's own card holds more back from that app.
2. Run the command the app's **Connect** shows, once, in a terminal.
   Each widens what the host allows, beyond reaching the engine:

   - Claude Code: a command that starts with `roleband ` runs outside Claude
     Code's sandbox, with no limit on the files or network it reaches, and a
     permission rule lets Claude Code run it without asking. On Windows a second
     rule does the same for Claude Code's PowerShell tool, unless a Bash deny rule
     keeps that tool off: turning it back on would free what the Bash rule stops, so
     the command leaves that choice to the person and changes nothing.
   - Codex: `network_access = true` opens all network access, not only the
     engine's, to every command Codex runs in its workspace-write mode. Codex
     has no setting for loopback alone.

   ```bash
   roleband connect claude-code --apply
   ```

   or `roleband connect codex --apply`. `--print` shows the change, and these
   costs, without making it. Any other host is refused as `unsupported_host`.
   The person can also ask the assistant itself to run `roleband connect
   --apply`: with no host named, the command connects the host it runs in,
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

The Mac app writes the `roleband` command to `~/.local/bin` each time it starts
its engine. That folder must be on `PATH`, since the host runs the command by
name and Claude Code's permission rule matches only `roleband `; `connect` says
so when it is not, with the line to add to the shell profile
(`export PATH="$HOME/.local/bin:$PATH"`). From a source checkout, `.venv/bin/python -m tracker.cli` in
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
| `roleband` | The person asks about their job search | `SKILL.md`: how to use the command |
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
file new in this version, leave out one the person deleted, and never install
a skill `connect` has not installed there. Each answers a `skill_updated` or
`skill_outdated` warning when it does. Neither touches a folder whose sidecar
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
(`.venv/bin/python -m scripts.export_agent_operations`) and run, from
`backend/`:

```bash
.venv/bin/python -m pytest tests/test_agent_operations.py tests/test_agent_categories.py \
  tests/test_agents.py tests/test_cli.py tests/test_cli_connect.py tests/test_top_picks_skill.py \
  tests/test_api_intelligence_contract.py
```
