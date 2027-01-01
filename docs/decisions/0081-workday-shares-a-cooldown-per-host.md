# 0081 — Workday shares a cooldown per host

## Context

A Workday careers host can answer the listing, an individual posting, and its
description. Those requests can come from different app processes. Spacing
them with a shared pacer limits throughput, but an independent retry loop can
keep sending after the host has responded with HTTP 429.

## Decision

The shared HTTP path checks a cooldown by destination hostname, including on
redirects. A 429 from a Workday careers host publishes the pause as soon as the
headers arrive and ends that request. The app uses a valid `Retry-After` in
seconds or as an HTTP date. Without a usable header, the wait starts at 15
minutes and doubles on each subsequent throttled probe. Each wait is bounded
between one second and 24 hours.

The cooldown lives in a private folder alongside the app's shared pacing
files. A successful response from a request already in flight cannot clear the
pause. Once the wait expires, one worker can claim the next request. The claim
expires if the worker cannot get an answer. The scheduler checks the shared
cooldown before selecting due Workday hosts, and HTTP enforces it in every
worker, including manual refresh, description backfill and posting checks
that reach that host.
Description backfill excludes postings on cooling hosts before taking its batch.

## Consequences

- Other hosts can continue. Work on the paused host can resume after the wait,
  subject to its normal scheduling rules.
- A pause yields no evidence that a posting disappeared. Workday's listing
  and posting verification rules still decide what a response establishes.
- The same cooldown covers a Workday host reached through an employer-specific
  adapter or a redirect. Each company keeps its collection policy.
- [Cooldown tests](../../backend/tests/test_workday_cooldown.py) cover bounded
  waits, a single recovery probe, shared state across processes, and backfill
  continuing on a healthy host when older work is paused.

## Alternatives considered

- Each worker could use its own circuit breaker. A different worker could
  immediately send requests during the first worker's pause.
- A provider-wide cooldown would also pause independent Workday hosts that
  are still responding.
- An unbounded server-supplied wait could leave a host unavailable for years
  after a bad header.
