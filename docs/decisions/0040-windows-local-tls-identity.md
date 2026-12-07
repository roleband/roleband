# 0040: Windows local TLS identity snapshots

## Context

A stable browser hostname needs a server identity that outlives the engine and
renews offline without an application update. A certificate and its private key
written separately can disagree after interruption. Replacing a missing issuer
silently would also lose the connection to the person's existing browser trust.

## Decision

The identity library is separate from certificate-store enrollment. An engine
uses it only when the native host names a hostname in `ROLEBAND_TLS_HOST`; without
one it serves plain HTTP ([decision 0003](0003-windows-local-http.md), and for an installed
release [decision 0042](0042-windows-release-browser-address.md)).
The hostname is `roleband.localhost` or `roleband-trial-<32-hex>.localhost`, and
native integration must derive it from the package's validated release/trial identity.
The engine checks the name against its own identity too: an installed release
(`paths.RELEASE`) serves `roleband.localhost` and no other name, and a trial or source
engine serves only a trial name, so one asked for the release name stays on plain HTTP
([decision 0042](0042-windows-release-browser-address.md)). Which trial value the 32
hexadecimal digits carry is not fixed here, so the engine checks only a trial name's form.
The native host sets neither the variable nor reads format-2 discovery yet.
The identity lives in the account's retained state (`tls/`), so updates and
reinstalls keep the issuer the account trusted.

An identity uses a separate RSA-2048/SHA-256 issuer and server key. The issuer is
valid for 7300 days (20 years), so an account is asked to trust it once and the
issuer-expiry repair does not arise in an install's life. It has CA path length zero, server-authentication-only EKU and
critical name constraints permitting its DNS name, excluding child names and
excluding every IPv4/IPv6 address. Leaves contain exactly that DNS SAN, server-only
EKU and no CA capability. They last at most 90 days and never outlive their issuer.
Issuance backdates validity by five minutes. Renewal starts with 30 days left and
uses a fresh server key beneath the same issuer. An expired leaf can renew after
inactivity; an issuer with 30 days left, a clock before the identity, and missing,
damaged or incompatible material require explicit repair.

One bounded, versioned JSON snapshot contains both certificates and both keys,
bound to the hostname and Windows account SID. Private directory/file ACLs allow
only the account and SYSTEM, as for the existing retained credentials. Keys are
PKCS8 PEM protected by those ACLs, not encrypted by the application; this does not
protect an unencrypted whole-profile copy or a compromised account. Reparse
points and loose/foreign permissions are refused without read-time repair.

An exclusive sidecar lease serializes cooperating writers. The existing private,
flushed atomic publisher commits all material together. Readers open only the
committed name; they never adopt an orphan staging file. A process killed during
publication leaves either a complete old snapshot or a complete new one. A
failure after rename can have committed, so the next attempt rereads the snapshot.
Uncommitted private staging files may remain after process death.

TLS contexts load a committed leaf/key snapshot through a unique private PEM file,
which is removed after OpenSSL loads it.

Desktop startup creates the identity when its `tls/` directory does not exist, as
on the account's first start, and otherwise renews a due leaf before the API starts.
Creation writes the snapshot into a private sibling directory and renames that
directory to `tls/` once the record is complete, so `tls/` exists only with a committed
record. A first creation that fails or is killed before that rename leaves no `tls/`, and the next start
creates the identity again: no issuer was committed, so nothing can trust one. Its
staging directory may remain after process death; nothing reads it.
A record missing or damaged inside an existing directory needs repair. Removing the
whole directory makes the next start create a new issuer, which a browser trusting
the old one refuses until trust is enrolled again. Each API
process loads the leaf into one server context on the retained sockets. Every six
hours it renews a due leaf and loads it into that same context: handshakes after
the load present it, existing sessions keep theirs. It does not restart for a
renewal, which the native host's health watch would read as a failed engine. A
committed record naming another issuer is refused, not served. An identity that
cannot be served leaves that API process on plain HTTP.

Discovery format 2 names the `https://<hostname>:<port>` origin and the issuer
certificate. Clients dial the numeric loopback with the hostname as SNI, verify the
chain against that issuer alone (not the system store) and the exact hostname, then
the request and response proofs of decision 0003. Format 1 is a plain-HTTP engine
and stays readable.

## Consequences

Creation refuses any existing record, including corruption, and happens only when
the identity directory is absent. Read, renewal and context loading never create a
new issuer or modify OS trust.
Native setup/repair must check the exact issuer fingerprint in the interactive
account's trust store, obtain deliberate enrollment/repair consent, and track
owned trust separately. Ordinary package uninstall may retain that trust.

The child-name exclusion uses leading-dot DNS constraint behavior supported by
the tested OpenSSL, Windows and Chromium verifiers. It is not portable to every
validator: cryptography's optional Rust verifier rejects that syntax. Issuance
uses cryptography; the app's Python TLS transport uses OpenSSL. A new validator
requires explicit interoperability acceptance; constraints must not be weakened
to make it accept. The IP exclusions and complete lifecycle profile also need
installed-browser and signed-package acceptance before production activation.

Tests cover offline renewal across a year, inactivity, expiry and clock refusal,
actual fresh TLS handshakes, broad/child/IP/purpose rejection, account and hostname
binding, concurrent-writer refusal, storage failure, real Windows rename denial
and process termination on either side of publication. They also cover creation only
where no identity directory exists, a first creation failing or killed before its
directory is in place and the next start creating it, a live context taking a renewed leaf, and the real API serving
HTTPS to clients pinning the issuer, refused by a client pinning another, and
falling back to plain HTTP, including when asked for a name its identity does not allow. Power loss, actual full
disk, two standard accounts, trust repair and live native/engine integration remain
separate acceptance checks.

## Alternatives considered

Directly trusting each self-signed leaf requires another trust-store change for
every new server key. An unconstrained parent issuer can bypass its constrained
intermediate. Neither provides the retained, restricted issuer boundary.

Independent certificate/key files need a separate generation-pointer transaction.
A single private snapshot keeps renewal atomic without selecting partially
written generations. A native non-exportable signing key would require a signing
bridge, and Python's TLS stack still needs access to a usable server private key.
