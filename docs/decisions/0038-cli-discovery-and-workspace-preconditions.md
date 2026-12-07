# 0038: CLI discovery and workspace preconditions

## Context

The Windows app uses an account-private discovery record with a rotating hostname,
port and control key. Numeric HTTP contexts alone cannot authenticate its agent
routes. Checking the workspace in a write's reply happens after its mutation;
receipts scoped to a different workspace cannot prevent that wrong-store write.

## Decision

Format 2 CLI contexts accept an absolute `state_dir` selector alongside format 1
numeric-loopback URL entries. The selector names retained state, never a secret
or a cached port. The client reuses the platform discovery reader's ownership,
permission and reparse checks, signs the exact request target and body, and
verifies a complete response proof before interpreting it. It keeps proxy and
redirect refusal, bounded responses and one absolute request deadline. A read
retries at most once if verified private discovery changed. Each send of a
write reads discovery again and, after an unverified reply (which no holder of
its key sent), is sent once more if discovery changed; it keeps the same
target, so the same workspace and idempotency key. Above that, a keyed write
is resent after a failure that left it unsent or its reply lost, up to three
attempts within its deadline, each under the same workspace and idempotency key
and each reading discovery again, so a resend can reach an engine whose
discovery changed. A context that names a numeric address reads no
discovery.

The production Windows engine publishes `app` only after claiming its state.
Source and synthetic trial engines do not publish it. Supported context writers
hold a bounded exclusive sidecar lock across read, merge and atomic replacement.
They retain workspace pins, unrelated entries and the current selection. They
refuse foreign or unreadable documents, and detect intervening foreign edits
before replacement. Arbitrary writers that ignore the lock cannot be given an
unconditional preservation guarantee. A format 2 upgrade is deliberate: an older
client refuses it; a publisher never silently downgrades the document.

Before dispatching a write, the client binds its intended workspace into the
reserved query field `_roleband_workspace`. The request signature covers this
field, unlike an additional unsigned header. Admission validates exactly one
well-formed value and compares it before parsing domain input, receipt lookup or
mutation. The field is transport metadata and is excluded from operation input
and its idempotency hash. Signed writes require it. Unsigned legacy integrations
retain their existing omission behavior; a value they supply is always checked.
Old engines reject this unknown field through strict input validation, so a new
client cannot silently use a write path without the precondition.

An unpinned invocation establishes its workspace through status before its first
mutation and keeps it through every retry. A caller-supplied idempotency key
requires a context pin or `--expected-workspace`, so manual uncertain-result
recovery does not silently establish a new workspace. That option cannot replace
a different context pin. Successful writes report the expected workspace beside
the key; transport failures retain it in their details.

## Consequences

The shared Python client can use the current Windows HTTP authentication boundary
while Mac and source URL contexts remain usable. This does not supply a Windows
console alias or change browser origins, certificates or port persistence. Those
surfaces require their own native and installed-package verification before a
production release. No TLS credential is shared across installations, and this
decision introduces no certificate or trust-store changes.
