import Darwin
import Foundation

/// How long a test waits for something that should happen. Each wait ends as soon as it does, so
/// only a broken build waits this long, and a busy Mac has room to be slow.
let patience: TimeInterval = 60

/// Waits until `condition` holds and says whether it did. It looks once more after the limit: a busy
/// Mac can resume a test long past it, with the condition met in the meantime.
func eventually(within limit: TimeInterval = patience, _ condition: () async throws -> Bool) async throws -> Bool {
    let deadline = ProcessInfo.processInfo.systemUptime + limit
    while true {
        let last = ProcessInfo.processInfo.systemUptime >= deadline
        if try await condition() { return true }
        if last { return false }
        try await Task.sleep(for: .milliseconds(10))
    }
}

/// Tests share one thread per core with the code they test, so a fixture that blocks while it waits
/// for a program holds up every other test. These waits suspend instead.
extension Process {
    /// `waitUntilExit()` also waits on the run loop of the thread that launched the
    /// process. An async test resumes on any thread of the pool, so that wait can
    /// miss the exit and never return. `isRunning` does not depend on the thread.
    func reap() async throws {
        while isRunning { try await Task.sleep(for: .milliseconds(10)) }
    }

    /// Ends a fixture process from a `defer` or `deinit`, which cannot suspend: it is killed, and
    /// Foundation collects it.
    func discard() {
        if isRunning { kill(processIdentifier, SIGKILL) }
    }
}
