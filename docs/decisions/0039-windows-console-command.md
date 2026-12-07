# 0039: A packaged console command on Windows

## Context

An assistant invokes a command with its own arguments, streams and working
directory and waits for an exit status. Tray activation redirects a second
instance into the existing UI and does not provide that contract. Windows
package execution also affects whether a child can execute the bundled Python.

## Decision

Ship `RoleBand.Command` as a console executable in the package's `Command`
directory. Declare an independent, hidden, multi-instance console application
with an App Execution Alias: `roleband.exe` in production and `roleband-trial.exe`
in trials. Windows owns alias registration and removal; the application does not
write a command file or change PATH.

The console invokes the shared `packaged.py client` with the package-relative
Python and `-I -B`. It preserves the caller directory, environment selectors and
argument boundaries, never consults a shell or searches PATH for an interpreter,
and returns the Python process's exit status. When it cannot start that process
it exits 1, the client's internal error, never the retryable 3. The operation implementation stays
in the shared Python CLI.

The process enters a kill-on-close Windows job before starting children and
retains its sole job handle until OS exit. Children inherit containment. Ctrl+C
reaches Python through the shared console while the hosts wait for its result;
ending a host closes its job and ends descendants. A caller without standard
input supplies an empty NUL stream.

The Python CLI on Windows waits on its signal socket together with the active
network socket. Python's C signal handler can wake this wait while a peer is
silent; socket shutdown alone does not wake Windows select. Reads and writes
use nonblocking I/O after readiness, and the request deadline wakes the same
wait. The CLI returns its interrupted envelope and exit status 130 while the
engine keeps work it already accepted. Other platforms keep their normal signal
handling, and an embedding host keeps an existing signal wakeup descriptor.

Native process creation duplicates and whitelists only the standard handles.
This explicitly preserves redirected streams without requiring a console window.
The packaged bootstrap uses the same desktop-app policy as the GUI host but
waits, forwards streams and returns the child status. A process-local environment
marker prevents recursion while preserving every original argument. Independent
commands do not use GUI single-instance activation.

Production keeps normal CLI context selection. A trial's default config is
`cli.json` under its own retained state, with no production fallback. A nonempty
explicit `ROLEBAND_CLI_CONFIG` remains authoritative. Resolving a production
command does not require opening engine state or looking up the user's profile.
Trial clients refuse host setup and leave installed assistant skills untouched.
Windows setup reports PATH lookup and alias settings separately from verifying
an engine connection; it never executes an arbitrary command to identify it.

## Consequences

Assembly publishes a self-contained .NET console host, includes the shared
Python entry point and hashes both with the bundle. Each command has independent
streams and lifecycle while sharing the Mac CLI's operation contract.

The [alias schema](https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-uap5-appexecutionalias)
and [Windows job semantics](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
define the OS boundary. Native process tests and SDK manifest validation are
necessary checks. Development registration can prove runtime identity and alias
activation without signing. A signed installed MSIX must also prove alias invocation from
PowerShell/cmd, package-context inheritance into Python, streams, cancellation,
disabled/conflicting aliases and update/uninstall behavior. An unpackaged
executable cannot establish that acceptance.
