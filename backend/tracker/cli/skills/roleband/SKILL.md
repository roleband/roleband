---
name: roleband
description: Read and update the person's job search in RoleBand (opportunities, pursuits, companies they follow, recipes, radar) through the `roleband` command. Use when the person asks about roles, companies, pay or applications they track in RoleBand, or asks to follow or stop following a company.
---
<!-- roleband skill, version 9. `roleband connect` installed this file and `roleband capabilities` keeps it current; once you edit it, neither changes it. -->

# RoleBand

`roleband` reaches the RoleBand engine running on this computer. Pass `--json` on every call and start the command with `roleband` itself: a variable set before it (`ROLEBAND_AGENT=1 roleband ...`) makes the host ask the person first. Where `roleband` is a tool rather than a shell command, call the tool named `roleband` and put the words after `roleband` in its arguments, one each: `capabilities --json` is `["capabilities", "--json"]`. Every call prints exactly one JSON envelope: read `ok` first, then `data`, or `error.code` and `error.message` when `ok` is false.

1. Start with the `capabilities` command to see what this engine offers: `data.resources` gives what each resource is for and the ids of its operations, and `data.unavailable` names the operations the person's settings turn off.
2. Before calling an operation, run the `describe` command with an id from that list. It gives what the operation does, its input schema, its effects and the setting that controls it.
3. Call an operation by its id as words: `opportunities.search` is `roleband opportunities search`. A field the operation's address names is an argument (`roleband opportunities get 4821`); a plain value or list field is a flag (`level_band` is `--level-band`; repeat a list flag for more values). A nested field, such as the `document` of `recipes validate`, has no flag: give it in one JSON object with `--input @FILE`, or `--input -` reading `echo '{...}' | roleband ...`. Arguments and flags add the fields that object leaves out; a field given both ways fails with exit 2. `--help` after the command lists the flags.
4. A filter value that names nothing fails with exit 2, and `error.next_actions` names the lookup that lists the accepted values, such as `roleband vocabulary list --kind location`. When `meta.next_cursor` is set, pass it as `--cursor` for the next page.
5. Any answer may end in more to read. Its `data.continue_with` (on a cut detail view, `data.excerpt.continue_with`) lists the calls that read the rest, each an operation and its arguments: make them as given, laid out as in step 3 (`description_from` is `--description-from`). `opportunities get ID` is the posting's facts and names its text that way, and `describe` names the output schema.

## Changing data

Read `roleband status --json` first. `WORKSPACE` in write examples means its envelope's
`workspace_id`; pass that exact value as `--expected-workspace`. Keep it and the
original key when retrying, even if discovery or the answering workspace changes.

1. Read the item first: `roleband pursuits get ID --json`. Pass its `data.revision` as `--if-revision` (0 when the role has no pursuit yet).
2. Pass `--expected-workspace WORKSPACE` and `--idempotency-key KEY`, a token of your own for this one change, such as `task-17-follow-up` (8 to 128 letters, digits and `_.:-`).
3. A field you leave out stays as it is. A flag sets a value; to clear one, send an explicit null: `echo '{"next_action_due": null}' | roleband pursuits patch 4821 --input - --if-revision 12 --expected-workspace WORKSPACE --idempotency-key task-17-follow-up --json`.
4. With no answer, or exit 3 or 8 with `error.retryable` true, run the same command again once, with the same key and expected workspace: a change that landed answers again with `meta.replayed` true and is never made twice. A new key could make it twice.

The exit status says what to do next. When the command prints no JSON, it could not start at all: tell the person what it wrote to standard error.

| Exit | Meaning | Next step |
|---|---|---|
| 0 | Done | Use `data` |
| 1 | Something failed inside RoleBand or this command | Do not retry; tell the person what `error.message` says |
| 2 | The input is wrong, or the operation does not exist | Fix the input; check `roleband capabilities`. `context_required` means no engine is set up for this command: tell the person |
| 3 | No engine answered, or another workspace did | `workspace_mismatch`: the workspace you expected is not the one this context or RoleBand holds; do not retry, tell the person what `error.message` says. Otherwise, when `error.retryable` is true, retry a change under its key once; then ask the person to open RoleBand |
| 4 | The person's settings refuse it | Tell the person which setting `error.details` names; do not work around it |
| 5 | Not found | Look the item up again |
| 6 | It changed since you read it | Read it again, then decide |
| 7 | The person has to decide | Show them the proposal |
| 8 | Out of time, or too many calls | When `error.retryable` is true, retry once, a change under its key; then tell the person |
| 9 | Part of a batch answered, not a failure | Use what `data` holds; `error.message` names where the items that did not resolve are listed, such as `data.not_found` |
| 10 | This command and the engine do not speak the same version, or the command cannot reach that engine yet | Do not retry; tell the person what `error.message` says, such as to quit and reopen RoleBand |

Never repeat a change under a new key after a failure, and never reach the engine's database or web routes another way.

## Following companies

When the person asks you to follow a company, or to stop following one, do it here: never send them to the app for it.

1. `roleband companies find --query DeepMind --json` lists the companies by that name the person can follow, followed or not, each with its `slug`, whether it is `followed`, whether it is `followable`, and whether following it `needs_agreement`. `companies list` lists only the companies already followed.
2. `roleband companies follow SLUG --expected-workspace WORKSPACE --json` follows it. `first_scan` says when its roles are read: `now`, a scan starts at once and its roles arrive on the Radar when it ends; `on_schedule`, with the rest, as for a company read before or whose site is paused or asked RoleBand to wait; `on_request`, only when the person asks; `when_readable`, with `readable` false, once RoleBand can read its careers site: it stays followed until then.
3. A company whose careers site limits automated collection, or that is read only at the person's direction, stops with exit 7, `approval_required`. Show the person `error.details.agreement` word for word, as written, and ask whether they agree. Only after a clear yes, send that text back unchanged: `echo '{"agreement": "..."}' | roleband companies follow SLUG --input - --expected-workspace WORKSPACE --json`. Never send it without their yes, and never agree for them. When `error.details.directed` is true, also ask whether to scan it on the regular schedule or only when they ask, and send `"scan_on_schedule": false` for the second.
4. `roleband companies unfollow SLUG --expected-workspace WORKSPACE --json` stops following it. Its history is kept, and following it again brings it back.

These two need no `--idempotency-key`: repeating one changes nothing.

## Tidying duplicate postings

When the person asks you to go through their duplicates:

1. `roleband duplicates queue --json` lists the pairs worth a verdict, those touching the person's own roles first (`--mine` keeps only those). Each pair carries its evidence: the fields that differ, the days between the postings, and the passages only one of them has.
2. Decide from that evidence. `same_opening`: one role posted twice. `two_openings`: two openings for the same kind of role, such as another city or team. `different_roles`: unrelated roles. `unsure`: leave it for the person, with a reason that says what would settle it.
3. Send up to 50 verdicts in one call, each with a one-line reason the person will read: `echo '{"verdicts": [{"pair": "lineage-12", "verdict": "same_opening", "reason": "Same text, posted again after 30 days"}]}' | roleband duplicates decide --input - --expected-workspace WORKSPACE --idempotency-key dup-batch-1 --json`.
4. A pair the person decided themselves comes back `refused` with `decided_by_person`: their verdict stands. The person sees your verdicts marked in the app's duplicate review, with your reasons, and can change any of them there.
5. Tell the person how many pairs you decided and which ones you left for them.
