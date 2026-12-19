# 0041: Windows retained browser ports

## Context

A local browser address must survive an engine restart. Choosing an ephemeral
port in the native host and closing its probe leaves a race before the API binds.
Windows accounts also share TCP ports. A replacement suggested to one account
can be occupied before that person accepts it.

## Decision

The desktop supervisor chooses the port under its retained-state lease. The
native host supplies the preferred port, 8010, rather than an ephemeral probe;
the Microsoft Store copy's is 8120 ([decision 0049](0049-the-store-copy-is-its-own-app.md)).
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
only their duplicates. Both families are required wherever the system has an
IPv6 loopback: a busy `::1` is a conflict like a busy `127.0.0.1`, never a reason
to serve one family. Only a system on which `::1` cannot be bound at all, because
the family is unsupported or the address does not exist, is served on IPv4
alone; there no program can listen on `::1`, and browsers reach `127.0.0.1`. The
API process applies the same rule to the sockets it receives.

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

A serving engine moves to another port the same way. The native host asks on the
parent-only stdin pipe, naming the engine marker, the port and a new request
identifier. The supervisor binds the new loopbacks beside the ones it serves and
records an attempt whose previous port is the selection; the API process restarts on
the new sockets, the API proves them ready, and native acceptance commits them as at
startup. Only after that commit does the supervisor close the sockets it moved from,
so the address that is still the selection is never free. A port in use is refused
without writing the record, with a free port after it when one is found. A new port
not proven and accepted within two minutes is abandoned: the supervisor restores the
previous attempt and restarts the API on the sockets it kept. Each refusal is a
private file of this engine session naming the request it answers, which the API
reports in its health; it holds nothing a restart reads. A crash during a move
restarts on the committed selection, like any unfinished attempt.

Once a move commits, the old port is free, and another account's program can listen
there. A tab still open at the old address that reloads would show that program its
stored browser key. Browser keys therefore belong to the origin they were issued at
([decision 0003](0003-windows-local-http.md)): the API process at the new port adopts
none of the old origin's keys and removes them from the engine session, so no key read
at the old address verifies at the new one, nor at the old one if the engine later
moves back. Once an API process has started at the new port, an abandoned move that
returns the engine to the port it left finds those keys gone as well.

## Consequences

The saved choice survives ordinary restarts and recovery, while a conflict can
wait indefinitely without exhausting the native preparation deadline. Another
account's process is treated only as an occupied port: its executable, command
line and credentials are never inspected. Socket ownership does not authenticate
an HTTP server; signed discovery and requests remain necessary.

This changes port selection and startup conflict recovery, not the browser
hostname or transport; an installed release's fixed hostname is
[decision 0042](0042-windows-release-browser-address.md). A move restarts
the API process, so tabs open at the old address stop answering and must be reopened
from the app, usually even after an abandoned move; what the browser keeps per address (theme,
language, saved filters) starts fresh at the new one; the data does not move. The native host does not count the API's restart as a failure
while the move it asked for is unanswered, including the API's return to the old port
after the engine reports the move failed, until the engine serves that port again.

The blocked-port policy follows the [Fetch standard](https://fetch.spec.whatwg.org/#port-blocking).
The Python desktop path and the native host consume the same file. Mac startup
keeps its existing policy and lifecycle.
