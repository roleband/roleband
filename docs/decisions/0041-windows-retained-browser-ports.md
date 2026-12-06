# 0041: Windows retained browser ports

## Context

A local browser address must survive an engine restart. Choosing an ephemeral
port in the native host and closing its probe leaves a race before the API binds.
Windows accounts also share TCP ports. A replacement suggested to one account
can be occupied before that person accepts it.

## Decision

The desktop supervisor chooses the port under its retained-state lease. The
native host supplies the preferred port, 8010, rather than an ephemeral probe.
The engine and native controls share `browser_ports.json`: ports 1024 through
65535, excluding the Fetch standard's browser-blocked ports. First use searches
at most 100 ports after the preferred port. A saved port that is occupied waits
and retries; it does not silently change the person's address. The native
Settings problem offers a suggestion and a manually entered alternative. The
engine rechecks every choice by actually binding it.

The supervisor retains exclusive IPv4 and IPv6 loopback sockets on the same
port. IPv6 is v6-only; neither socket binds a wildcard. An API process receives
duplicates over the existing private, descendant-checked socket handover. API
stop, crash and restart never release the supervisor's handles. Borrowers close
only their duplicates. Both families are required; a disabled or unavailable
IPv6 stack fails rather than advertising an address whose other family the
engine does not own.

The supervisor starts listening before API handover. On Windows a wildcard
listener can coexist with an exclusive specific-address bind. A merely bound
socket does not keep a connection from reaching that wildcard; the retained
loopbacks must already listen so incoming connections queue for the engine.
Traffic ownership, rather than refusal of every wildcard bind, is the contract
([Windows socket security](https://learn.microsoft.com/en-us/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse)).
Endpoint-table checks before and after binding refuse an existing wildcard
listener, so taking a specific loopback does not take that server's local traffic.
The checks use addresses, ports and listening state; they do not open the other
process or inspect its executable or command line. A wildcard started later can
coexist, but the retained specific listeners keep the engine's traffic.

One private atomic record binds the Windows SID, durable database workspace,
engine marker, previous selection and fresh adoption attempt. Binding publishes
an uncommitted candidate. The API's signed health response independently reads
its database workspace and proves its actual serving port ready. The supervisor
checks that response before publishing readiness for native acceptance. Only an
acceptance on the parent-only stdin pipe naming that marker, workspace, attempt
and port can commit the new selection; a fresh authenticated response must still
match. The native host opens the browser only after it observes the committed
selection, then acknowledges it. Repeated acceptance and acknowledgement are
idempotent. Ordinary readiness stays masked until commit for clients that do not
understand port adoption.

A restart trusts only the committed selection, never an unfinished candidate.
A crash after commit retains the choice even if the native acknowledgement was
lost. The publisher's rename is the commit boundary; an error after rename may
have committed, so recovery rereads the complete snapshot. A corrupt, foreign or
future-version record is refused and preserved. A record saved for another
workspace, as after restoring or recreating the database, is not a refusal: it
is kept beside the record under that workspace's name and this workspace starts
as though it had no saved port, so the engine is never stuck on a choice that
belongs to other data. A byte lease serializes writers, and an unexpected record
change is a refusal.

## Consequences

The saved choice survives ordinary restarts and recovery, while a conflict can
wait indefinitely without exhausting the native preparation deadline. Another
account's process is treated only as an occupied port: its executable, command
line and credentials are never inspected. Socket ownership does not authenticate
an HTTP server; signed discovery and requests remain necessary.

This changes port selection and startup conflict recovery, not the browser
hostname or transport. The random HTTP hostname remains until the certificate
enrollment, repair, renewal and browser acceptance work described in
[decision 0040](0040-windows-local-tls-identity.md) is integrated. Changing a port
while an engine is already ready requires a separate retained-socket handoff;
these controls are offered during startup conflicts only.

The blocked-port policy follows the [Fetch standard](https://fetch.spec.whatwg.org/#port-blocking).
The Python desktop path and the native host consume the same file. Mac startup
keeps its existing policy and lifecycle.
