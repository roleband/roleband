# 0003. Windows retained state and local HTTP authentication

## Context

Loopback ports are shared by Windows accounts. A checkout hash identifies code,
not an account or a running engine. A listener replacing a stopped engine must
not receive a reusable credential. Reusing a browser origin also lets a foreign
listener poison cached page code for a later engine.

## Decision

Windows retained state comes from the LocalAppData known folder, under RoleBand.
An absolute ROLEBAND_STATE_DIR overrides it for isolated development. Database,
cache, plugin and Fernet-key overrides remain explicit. Native ACLs protect
credentials, preparation state and discovery before sensitive files are created.

Packaged Windows HTTP always authenticates. Source development can enable the
same boundary with ROLEBAND_LOCAL_AUTH=1. Other source and Mac entry points retain
their existing access contract.

Each HTTP process holds an account-private discovery lock and generates a new
256-bit control key. The desktop supervisor gives each engine a random 128-bit
hostname under .localhost and an empty set of browser keys in the account-private
launcher/engine-session.json, which its API processes adopt and which ends with the
engine; any other HTTP process generates its own hostname. An installed release
uses one fixed hostname instead ([decision 0042](0042-windows-release-browser-address.md)).
Its exclusive sockets bind loopback addresses only, never a wildcard: 127.0.0.1, and
::1 too for a desktop engine when the system has an IPv6 loopback ([decision 0041](0041-windows-retained-browser-ports.md)).
Windows startup refuses authenticated mode outside the exclusive-socket entry point.
Because an engine's hostname outlives its API processes, the supervisor binds those
sockets and holds them while API processes come and go, handing each API process
duplicates (`socket.share`) through a one-time file in the account-private launcher
directory, once the process has asked for it there under its own process ID and is
one of the processes the supervisor started. An API restart never frees the port, so
no other account's listener can answer at the engine's origin between API processes
and read a tab's stored browser key. A port move (decision 0041) frees the old port
once the new one commits, while tabs may still show the old address: a listener there
can read such a tab's key. Each browser key therefore belongs to the origin it was
issued at (see below) and verifies nowhere else. Discovery records the actual origin
and control key in launcher/http-engine.json. Native clients check its ownership and ACLs, connect
directly to 127.0.0.1 without DNS, proxies or redirects, and send the recorded Host.
The browser uses the engine's hostname, isolating its cache and tab storage
from earlier engines even when the port is reused; a release's fixed hostname
gives that up, as decision 0042 records. Localhost subdomains follow
[RFC 6761](https://www.rfc-editor.org/rfc/rfc6761.html#section-6.3). Browser support
still requires real acceptance on the supported Windows browser configuration.

Requests use HMAC-SHA256 with a request domain separator, key identifier, integer
Unix timestamp, random 128-bit nonce, method, exact origin, raw path and query,
and the SHA256 digest of the UTF8 body, joined by newlines. Signatures expire
after 45 seconds and accepted nonces cannot be reused. Replay memory is bounded
and refuses work at capacity. Replay memory and ticket lifetimes run on the
monotonic clock, and accepted nonces are kept for two signature
windows plus 45 seconds, so a backward wall-clock step of up to 45 seconds in all,
the size of an ordinary time correction, keeps every key and still refuses a used
signature within one API process; across API processes the bound below holds instead.
A larger step publishes a new control key in discovery, ends browser sessions and
clears replay memory, so no signature from before the step verifies; native and
engine clients read discovery before every request and continue without a restart.
Responses authenticate the request's Authorization value, response status and
complete response-body digest under a separate domain separator. A route that fails
before its answer is proved still answers a proved 500, so a client reads the engine's
own failure, not another listener's. The transport bounds requests and responses to
16 MiB.

All API reads, writes, health and documentation require authentication. HTTP
upgrades are refused. Host and Origin must match the exact discovered origin,
including its port. The existing host, unsafe-origin, simple-content-type and
dashboard CSP protections remain in force. Public dashboard files expose no
account data.

Authenticated native control issues a browser-only ticket valid once for 60
seconds. The ticket travels in the URL fragment and is removed before app startup
requests or diagnostics. Its exchange returns a separate tab credential. That key
stays in memory/sessionStorage and signs requests; it is never sent as a bearer
or cookie. A tab the dashboard itself opens on one of its screens starts with a copy
of that storage and signs with the same key. That includes the tab a person asks for
by clicking a link to one of its screens with Ctrl, Cmd or Shift held or with the middle
button: the browser would open it without the copy, so a page that holds a key opens it
instead, and the new page gets no hold on it. No key is issued or sent for this. A tab
opened from a typed or bookmarked address starts with no copy and is locked, even beside
a signed-in one. The page is not told when a link is opened from the browser's own menu
or dragged to the tab bar, so it cannot open those tabs instead. Browser credentials last as long as the engine and cannot issue another
handoff. The engine keeps 32; opening another ends the oldest. An API process
records a browser key, with the origin it was issued at, before returning it, and
adopts the recorded keys of the origin it serves when it starts, so an API restart
keeps open tabs. It drops the keys of any other origin from the record, so after a port
move, or a change between HTTPS and plain HTTP, no tab of the old origin is served
again, even if the engine later returns to that origin; those tabs reopen through the
app. A record of the earlier format names no origins, and none of its keys is adopted.

A new API process has no memory of the nonces its predecessor accepted. It refuses
an adopted key's signatures stamped in or before the second it started, and those at
or before the highest stamp its predecessor recorded accepting from a browser key. An
API process records that stamp whenever it writes the session record and as it
closes, before it releases discovery, so after an API restart within a tolerated
backward clock step no signature the previous process accepted verifies again. A
process that ends without closing, as in a crash, records nothing at its end: the next
one knows the stamp written when a key was last issued. If the wall clock also went
back after that, by up to the tolerated 45 seconds, a signature the crashed process
accepted since can verify once more at the next one, within its 45-second window.
Capturing it needs a view of this account's loopback traffic or browser, which is
outside this boundary.

A refusal for these reasons is a 401 without a proof, like any refusal, so a tab
signs a request refused that way once more, in a later second than the refusal, when
its clock reaches one within two seconds; a refusal that lasts longer, after a
backward step met by an API restart, needs reopening through the app. Any other reply
without a proof, a second one, or an invalid response proof holds the browser
connection closed until a fresh app handoff. An engine restart or a large clock step requires
reopening through the app.

The schema-free preparation responder uses the same control authentication and
discovery. On Windows it has its own ephemeral port, avoiding an exclusive-socket
rebind during TCP TIME_WAIT. Discovery rotates when the full API becomes ready.

## Consequences

The Windows host must follow private discovery and authenticated health, not a
fixed browser URL or a public installation hash. It must open the browser through
the ticket request. A loopback listener can deny service but cannot learn a
reusable key from signed control traffic. Compromise of the same Windows account
or browser scripts is outside this boundary. This is not a network-facing login
system, and the API remains unsuitable for network exposure.

Real two-standard-account acceptance, packaged state retention and browser
lifecycle acceptance remain separate release requirements.

## Alternatives considered

- **A tab without a key asking an open signed-in tab for one**, over a
  `BroadcastChannel`. It would sign in every new tab, typed addresses too, but
  any page at the origin could ask. At a release's stable address
  ([decision 0042](0042-windows-release-browser-address.md)) a page another
  account's program served while the engine was stopped could stay open and be
  given a live key once the engine runs.
- **The engine issuing each new tab a key of its own.** A browser key could then
  obtain more keys, which the rule against another handoff prevents, and since the
  engine keeps 32, opening many tabs would end the key of the one they came from.
- **The key in localStorage.** Every tab at the origin would be signed in, with no
  signed-in tab open, and a later listener at a stable address could read it.
