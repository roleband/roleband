import Darwin
import Foundation
import Testing
@testable import LauncherCore

private final class HostClock: @unchecked Sendable {
    private let lock = NSLock()
    private var value: TimeInterval = 0
    func read() -> TimeInterval { lock.withLock { value } }
    func advance(_ seconds: TimeInterval) { lock.withLock { value += seconds } }
}

/// The interpreter behind the system's `python3`, which only starts another program in its place.
private let systemPython = Task {
    let probe = try await CommandRunner.run(executable: URL(fileURLWithPath: "/usr/bin/python3"),
                                            arguments: ["-I", "-c", "import sys; print(sys.executable)"], timeout: patience)
    let path = probe.text.trimmingCharacters(in: .whitespacesAndNewlines)
    guard probe.exitCode == 0, path.hasPrefix("/") else { throw HostProblem.invalidConfiguration }
    return path
}

private struct HostFixture: Sendable {
    let root: URL
    let configuration: HostConfiguration
    var data: URL { configuration.data }

    init(script: String = "import os,pathlib,time\n(pathlib.Path.home() / '.roleband/engine-ready').write_text(os.environ['ROLEBAND_ENGINE_OWNER'])\ntime.sleep(3600)\n",
         port: Int? = nil) async throws {
        // Each fixture has its own port: two hosts checking one port at once find it taken.
        let port = try port ?? quietPort()
        root = FileManager.default.temporaryDirectory.appendingPathComponent("host \(UUID().uuidString)")
        let home = root.appendingPathComponent("home")
        let resources = home.appendingPathComponent("Applications/RoleBand.app/Contents/Resources")
        for folder in [resources.appendingPathComponent("python/bin"), resources.appendingPathComponent("engine")] {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        }
        try PropertyListSerialization.data(fromPropertyList: ["CFBundleIdentifier": "com.roleband.launcher"], format: .xml, options: 0)
            .write(to: resources.deletingLastPathComponent().appendingPathComponent("Info.plist"))
        try FileManager.default.createSymbolicLink(atPath: resources.appendingPathComponent("python/bin/python3.12").path,
                                                 withDestinationPath: try await systemPython.value)
        try Data(script.utf8).write(to: resources.appendingPathComponent("engine/packaged.py"))
        let identity: [String: Any] = ["product": "roleband", "format": 1, "version": "0.1.0", "api_origin": "http://127.0.0.1:\(port)",
                                      "instance": "0123456789abcdef01234567"]
        let installation = try JSONDecoder().decode(Installation.self, from: JSONSerialization.data(withJSONObject: identity))
        configuration = try HostConfiguration(resources: resources, home: home, installation: installation)
    }

    func host(clock: HostClock = HostClock(), healthy: Bool = false, grace: TimeInterval = 0.1,
              automatic: Bool = false, stopInterval: Duration = .milliseconds(25)) -> EngineHost {
        EngineHost(configuration: configuration, now: { clock.read() }, readStatus: { installation in
            if !healthy { throw ConnectionProblem.unavailable }
            var identity = try JSONSerialization.jsonObject(with: JSONEncoder().encode(installation)) as! [String: Any]
            identity["status"] = ["observed_at": "2026-10-29T12:00:00Z", "activity": "idle", "attention": [], "model": "ready"]
            return try StatusClient.decode(JSONSerialization.data(withJSONObject: ["db": "ok", "launcher": identity]),
                                           status: 200, installation: installation)
        }, automatic: automatic, stopGrace: grace, monitorInterval: .milliseconds(10), stopInterval: stopInterval)
    }

    func token() throws -> String {
        let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: configuration.record)) as! [String: String]
        return try #require(raw["token"])
    }

    /// Python's `write_text` creates the file empty before it writes, so an empty file is not there yet.
    func waitFor(_ name: String) async throws -> Data {
        let url = data.appendingPathComponent(name)
        var bytes = Data()
        if try await eventually({ bytes = (try? Data(contentsOf: url)) ?? Data(); return !bytes.isEmpty }) { return bytes }
        if let log = try? String(contentsOf: configuration.log, encoding: .utf8) { print(log) }
        throw HostProblem.stopFailed
    }

    func remove() {
        if let saved = try? token(), let remaining = try? OwnedProcess.marked(saved) {
            for process in remaining where !process.isPostgres { try? process.signal(SIGKILL, group: true) }
        }
        if let pid = LaunchMode.runningServer(configuration.pgdata), let server = OwnedProcess.read(pid),
           server.isPostgres, server.matchesDatabase(configuration.pgdata),
           let path = LaunchMode.executable(pid), LaunchMode.isInsideApp(path) {
            try? server.signal(SIGINT)
            let deadline = ProcessInfo.processInfo.systemUptime + 2
            while server.isAlive && ProcessInfo.processInfo.systemUptime < deadline { usleep(1000) }
            if server.isAlive { try? server.signal(SIGKILL) }
        }
        try? FileManager.default.removeItem(at: root)
    }

    func waitForEngine() async throws {
        let expected = try token()
        if try await eventually({
            try (try? String(contentsOf: data.appendingPathComponent("engine-ready"), encoding: .utf8)) == expected
                && OwnedProcess.marked(expected).count == 1
        }) { return }
        if let log = try? String(contentsOf: configuration.log, encoding: .utf8) { print("readiness log: \(log)") }
        throw HostProblem.stopFailed
    }
}

private actor PreparationHealth {
    var service = "starting"
    func answer() -> EngineHealth {
        EngineHealth(preparation: EnginePreparation(database: service == "starting" ? "creating" : "ready",
            model: "waiting", service: service, downloadedBytes: 0, totalBytes: 100,
            tier: "fp32", reason: "offline", format: 1))
    }
    func finish(_ value: String) { service = value }
}

@Test(arguments: ["ready", "failed"])
func preparingForLongerThanTheStartupGraceKeepsTheSameChildUntilARealResult(result: String) async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let health = PreparationHealth()
    let host = EngineHost(configuration: fixture.configuration, now: clock.read,
                          readHealth: { _ in await health.answer() }, automatic: false, stopGrace: 0.1)
    try await host.start()
    do {
        try await fixture.waitForEngine()
        let token = try fixture.token()
        clock.advance(180)
        try await host.check()
        #expect(await host.state == .starting)
        #expect(try fixture.token() == token)
        clock.advance(180)
        try await host.check()
        #expect(await host.state == .starting)
        await health.finish(result)
        try await host.check()
        #expect(await host.state == (result == "ready" ? .running : .needsAttention))
        #expect(try fixture.token() == token)
    } catch { try? await host.stop(); throw error }
    try await host.stop()
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["ROLEBAND_HOST_TEST_RESOURCES"] != nil,
               "Requires an assembled standalone bundle for the real Postgres lifecycle test"))
func bundledPostgresStopsAfterClientsAndALeftoverStopsBeforeTheNextEngine() async throws {
    let resources = URL(fileURLWithPath: try #require(ProcessInfo.processInfo.environment["ROLEBAND_HOST_TEST_RESOURCES"]))
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.withoutEscapingSlashes]
    let enginePath = String(decoding: try encoder.encode(resources.appendingPathComponent("engine").path), as: UTF8.self)
    let fixture = try await HostFixture(script: """
    import json, os, pathlib, subprocess, sys, time
    sys.dont_write_bytecode = True
    sys.path.insert(0, \(enginePath))
    from tracker.platform.embedded_db import ensure_server
    server = ensure_server(pathlib.Path(os.environ['ROLEBAND_PGDATA']), database='host_fixture')
    job_code = '''
    import os, pathlib, signal, sys, time
    import psycopg2
    connection = psycopg2.connect(os.environ['FIXTURE_DSN'])
    def stopped(*args):
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            assert cursor.fetchone()[0] == 1
        connection.close()
        (pathlib.Path.home() / '.roleband/client-stopped').write_text('database still answered')
        sys.exit(0)
    signal.signal(signal.SIGTERM, stopped)
    print('ready', flush=True)
    time.sleep(3600)
    '''
    job = subprocess.Popen([sys.executable, '-I', '-c', job_code], start_new_session=True,
                           env=dict(os.environ, FIXTURE_DSN=server.dsn()), stdout=subprocess.PIPE)
    assert job.stdout.readline().strip() == b'ready'
    (pathlib.Path.home() / '.roleband/ready.json').write_text(json.dumps({'job': job.pid}))
    time.sleep(3600)
    """)
    defer { fixture.remove() }
    try FileManager.default.removeItem(at: fixture.configuration.python)
    try FileManager.default.createSymbolicLink(at: fixture.configuration.python, withDestinationURL: resources.appendingPathComponent("python/bin/python3.12"))
    try FileManager.default.createDirectory(at: fixture.configuration.log.deletingLastPathComponent(), withIntermediateDirectories: true)
    let initialize = "import pathlib,sys; sys.dont_write_bytecode=True; sys.path.insert(0, \(enginePath)); from tracker.platform.embedded_db import claim_cluster,ensure_server; pgdata=pathlib.Path(\(String(decoding: try encoder.encode(fixture.configuration.pgdata.path), as: UTF8.self))); claim_cluster(pgdata,'app'); ensure_server(pgdata,database='host_fixture')"
    let setup = try OwnedChild(executable: fixture.configuration.python, arguments: ["-I", "-c", initialize],
                               environment: fixture.configuration.environment(token: UUID().uuidString), log: fixture.configuration.log)
    let deadline = ProcessInfo.processInfo.systemUptime + 15
    while setup.running() && ProcessInfo.processInfo.systemUptime < deadline { try await Task.sleep(for: .milliseconds(10)) }
    #expect(!setup.running())
    if LaunchMode.runningServer(fixture.configuration.pgdata) == nil {
        print(try String(contentsOf: fixture.configuration.log, encoding: .utf8))
    }
    let leftover = try #require(LaunchMode.runningServer(fixture.configuration.pgdata))
    let oldServer = try #require(OwnedProcess.read(leftover))
    #expect(oldServer.isPostgres)
    let other = try await HostFixture()
    defer { other.remove() }
    try FileManager.default.createDirectory(at: other.configuration.pgdata, withIntermediateDirectories: true)
    try Data(contentsOf: fixture.configuration.pgdata.appendingPathComponent("postmaster.pid"))
        .write(to: other.configuration.pgdata.appendingPathComponent("postmaster.pid"))
    let wrongDatabase = other.host()
    await #expect(throws: HostProblem.processInspection) { try await wrongDatabase.start() }
    #expect(oldServer.isAlive)
    try? await wrongDatabase.stop()
    let host = fixture.host(grace: 10)
    do {
        try await host.start()
        _ = try await fixture.waitFor("ready.json")
        let server = try #require(LaunchMode.runningServer(fixture.configuration.pgdata))
        #expect(server != leftover && !oldServer.isAlive)
        let current = try #require(OwnedProcess.read(server))
        let token = try fixture.token()
        try await host.stop()
        #expect(!current.isAlive)
        #expect(LaunchMode.runningServer(fixture.configuration.pgdata) == nil)
        #expect(try OwnedProcess.marked(token).isEmpty)
        #expect(try String(contentsOf: fixture.data.appendingPathComponent("client-stopped"), encoding: .utf8) == "database still answered")
    } catch { try? await host.stop(); throw error }
}

@Test func ownedEngineStartsIsolatedInItsOwnGroupAndIgnoresAmbientSettings() async throws {
    let fixture = try await HostFixture(script: """
    import json, os, pathlib, sys, time
    folder = pathlib.Path.home() / '.roleband'
    (folder / 'observed.json').write_text(json.dumps({'pid': os.getpid(), 'group': os.getpgrp(),
        'env': dict(os.environ), 'isolated': sys.flags.isolated, 'argv': sys.argv[1:]}))
    time.sleep(3600)
    """)
    defer { fixture.remove() }
    let host = fixture.host(healthy: true)
    try await host.start()
    do {
        let bytes = try await fixture.waitFor("observed.json")
        let observed = try JSONSerialization.jsonObject(with: bytes) as! [String: Any]
        let env = try #require(observed["env"] as? [String: String])
        #expect(observed["pid"] as? Int == observed["group"] as? Int)
        #expect(observed["group"] as? Int != Int(getpgrp()))
        #expect(observed["isolated"] as? Int == 1)
        #expect(observed["argv"] as? [String] == ["supervisor", "run"])
        #expect(env["HOME"] == fixture.configuration.home.path)
        #expect(env["ROLEBAND_PGDATA"] == fixture.configuration.pgdata.path)
        #expect(env["ROLEBAND_DATABASE_URL"] == "")
        #expect(env["ROLEBAND_PACKAGED"] == "1" && env["PYTHONDONTWRITEBYTECODE"] == "1" && env["PYTHONNOUSERSITE"] == "1")
        #expect(env["ROLEBAND_API_HOST"] == "127.0.0.1" && env["ROLEBAND_API_PORT"] == String(fixture.configuration.port))
        #expect(env["PYTHONPATH"] == nil && env["ROLEBAND_SKIP_PREFLIGHT"] == nil)
        #expect(try OwnedProcess.marked(fixture.token()).count == 1)
        try await host.check()
        #expect(await host.state == .running)
    } catch { try? await host.stop(); throw error }
    let token = try fixture.token()
    try await host.stop()
    #expect(await host.state == .stopped)
    #expect(try OwnedProcess.marked(token).isEmpty)
    #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
}

@Test func unansweringEnginesBackOffThreeTimesThenRequireAnExplicitRestart() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock)
    try await host.start()
    do {
        for restart in 0..<3 {
            clock.advance(60)
            try await host.check()
            let failureAt = clock.read()
            #expect(await host.state == .backingOff(until: failureAt + pow(2, Double(restart))))
            let old = try? fixture.token()
            try await host.check()
            #expect((try? fixture.token()) == old)
            clock.advance(pow(2, Double(restart)))
            try await host.check()
            #expect(await host.state == .starting)
        }
        clock.advance(60)
        try await host.check()
        #expect(await host.state == .needsAttention)
        #expect(await host.lastFailure == "engine_unhealthy")
        clock.advance(1000)
        try await host.check()
        #expect(await host.state == .needsAttention)
        try await host.restart()
        #expect(await host.state == .starting)
    } catch { try? await host.stop(); throw error }
    try await host.stop()
}

@Test func healthyReadingsDoNotEraseTheRollingRestartBudget() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock, healthy: true)
    try await host.start()
    do {
        for restart in 0...3 {
            try await fixture.waitForEngine()
            try await host.check()
            #expect(await host.state == .running)
            let processes = try OwnedProcess.marked(fixture.token())
            #expect(processes.count == 1)
            for process in processes { try process.signal(SIGKILL) }
            while processes.contains(where: \.isAlive) { try await Task.sleep(for: .milliseconds(10)) }
            // The kernel can stop reporting the process before waitpid returns its status,
            // so the host may need another look before it sees the exit.
            #expect(try await eventually { try await host.check(); return await host.state != .running })
            if restart < 3 {
                clock.advance(pow(2, Double(restart)))
                try await host.check()
            }
        }
        #expect(await host.state == .needsAttention)
    } catch { try? await host.stop(); throw error }
    try await host.stop()
}

@Test func restartAttemptsAgeOutOfTheTenMinuteWindow() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock)
    try await host.start()
    do {
        for _ in 0..<5 {
            clock.advance(601)
            try await host.check()
            clock.advance(1)
            try await host.check()
            #expect(await host.state == .starting)
        }
    } catch { try? await host.stop(); throw error }
    try await host.stop()
}

@Test func quitReapsStubbornJobsInSeparateSessionsWithoutSignallingAnUnrelatedProcess() async throws {
    let fixture = try await HostFixture(script: """
    import json, os, pathlib, signal, subprocess, sys, time
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    job = subprocess.Popen([sys.executable, '-c', 'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print("job ready", flush=True); time.sleep(3600)'], start_new_session=True, stdout=subprocess.PIPE)
    job.stdout.readline()
    (pathlib.Path.home() / '.roleband/ready.json').write_text(json.dumps({'parent': os.getpid(), 'job': job.pid}))
    time.sleep(3600)
    """)
    defer { fixture.remove() }
    let unrelated = Process()
    unrelated.executableURL = URL(fileURLWithPath: "/bin/sleep")
    unrelated.arguments = ["3600"]
    try unrelated.runWithoutTestSockets()
    defer { unrelated.discard() }
    let host = fixture.host()
    try await host.start()
    do {
        _ = try await fixture.waitFor("ready.json")
        let owned = try OwnedProcess.marked(fixture.token())
        #expect(owned.count == 2)
        #expect(Set(owned.map(\.group)).count == 2)
        let began = ProcessInfo.processInfo.systemUptime
        try await host.stop()
        #expect(ProcessInfo.processInfo.systemUptime - began >= 0.1)
        #expect(owned.allSatisfy { !$0.isAlive })
        #expect(unrelated.isRunning)
    } catch { try? await host.stop(); throw error }
}

@Test func aSavedMarkerRecoversAnOrphanBeforeLaunchingAReplacement() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let host = fixture.host()
    let saved = UUID().uuidString
    try FileManager.default.createDirectory(at: fixture.configuration.record.deletingLastPathComponent(), withIntermediateDirectories: true)
    try FileManager.default.createDirectory(at: fixture.configuration.log.deletingLastPathComponent(), withIntermediateDirectories: true)
    try JSONSerialization.data(withJSONObject: ["token": saved]).write(to: fixture.configuration.record)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fixture.configuration.record.path)
    let orphan = try OwnedChild(executable: fixture.configuration.python, arguments: ["-c", "import time; time.sleep(3600)"],
                                environment: fixture.configuration.environment(token: saved), log: fixture.configuration.log)
    try await host.start()
    do {
        #expect(try OwnedProcess.marked(saved).isEmpty)
        // The kernel can stop reporting the process before waitpid returns its status.
        #expect(try await eventually { !orphan.running() })
        #expect(try fixture.token() != saved)
    } catch { try? await host.stop(); throw error }
    try await host.stop()
}

@Test func reclaimStopsAnOrphanAndReleasesOwnershipWithoutStartingAnEngine() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let saved = UUID().uuidString
    try FileManager.default.createDirectory(at: fixture.configuration.record.deletingLastPathComponent(), withIntermediateDirectories: true)
    try FileManager.default.createDirectory(at: fixture.configuration.log.deletingLastPathComponent(), withIntermediateDirectories: true)
    try JSONSerialization.data(withJSONObject: ["token": saved]).write(to: fixture.configuration.record)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fixture.configuration.record.path)
    // It ignores the request to end, so it is gone only if the reclaim waited for it and killed it.
    let script = "import pathlib,signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); (pathlib.Path.home() / '.roleband/orphan-ready').write_text('ready'); time.sleep(3600)"
    let orphan = try OwnedChild(executable: fixture.configuration.python, arguments: ["-c", script],
                                environment: fixture.configuration.environment(token: saved), log: fixture.configuration.log)
    defer { if orphan.running() { kill(orphan.pid, SIGKILL); _ = orphan.running() } }
    let lock = fixture.configuration.record.deletingLastPathComponent().appendingPathComponent("owned-engine.lock")
    let owner = open(lock.path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
    #expect(flock(owner, LOCK_EX | LOCK_NB) == 0)
    _ = try await fixture.waitFor("orphan-ready")
    await #expect(throws: HostProblem.alreadyOwned) { try await fixture.host().reclaim() }
    #expect(orphan.running())
    // Unlocked first: a program being started can hold a copy of the closed file for a moment.
    flock(owner, LOCK_UN)
    close(owner)
    try await fixture.host().reclaim()
    #expect(try OwnedProcess.marked(saved).isEmpty)
    #expect(try await eventually { !orphan.running() })
    #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
    #expect(!FileManager.default.fileExists(atPath: fixture.data.appendingPathComponent("engine-ready").path))
    let next = open(lock.path, O_RDWR | O_CLOEXEC)
    defer { close(next) }
    #expect(flock(next, LOCK_EX | LOCK_NB) == 0)
}

@Test func sourceEvidenceAndASecondOwnerCannotStartOrStopAnOwnedEngine() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let host = fixture.host()
    try await host.start()
    do {
        try await fixture.waitForEngine()
        let second = fixture.host()
        await #expect(throws: HostProblem.alreadyOwned) { try await second.start() }
        try await second.stop()
        #expect(try OwnedProcess.marked(fixture.token()).count == 1)
        try await host.stop()
        let registration = fixture.data.appendingPathComponent("launcher/installation.json")
        try Data("{}".utf8).write(to: registration)
        await #expect(throws: HostProblem.sourceInstallation) { try await host.start() }
        #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
    } catch { try? await host.stop(); throw error }
}

@Test func aDatabaseTheAppDidNotMakeIsNeverStarted() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    try FileManager.default.createDirectory(at: fixture.configuration.pgdata, withIntermediateDirectories: true)
    try Data("17\n".utf8).write(to: fixture.configuration.pgdata.appendingPathComponent("PG_VERSION"))
    let host = fixture.host()
    await #expect(throws: HostProblem.databaseOwnedElsewhere) { try await host.start() }
    #expect(!FileManager.default.fileExists(atPath: fixture.data.appendingPathComponent("engine-ready").path))
    #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
    try await host.stop()
}

/// An executable named postgres serving the app's database: from a checkout, outside any app bundle, or
/// the app's own. Built here rather than copied: macOS kills a system binary run from another folder.
private struct FakeServer {
    let process = Process()

    static func foreign(_ fixture: HostFixture) async throws -> Self {
        try await Self(fixture, in: fixture.root.appendingPathComponent("checkout/bin"))
    }
    /// The app's own server, started by the engine that owns `token`. It ignores every request to stop;
    /// with a `lingering` child, that child ends half a second after it.
    static func owned(_ fixture: HostFixture, token: String, lingering: Bool) async throws -> Self {
        try await Self(fixture, in: fixture.configuration.resources.appendingPathComponent("engine/bin"),
                       environment: [OwnedProcess.marker: token], arguments: lingering ? ["lingering"] : [])
    }

    private init(_ fixture: HostFixture, in folder: URL, environment: [String: String]? = nil, arguments: [String] = []) async throws {
        let pgdata = fixture.configuration.pgdata
        try FileManager.default.createDirectory(at: pgdata, withIntermediateDirectories: true)
        try Data("16\n".utf8).write(to: pgdata.appendingPathComponent("PG_VERSION"))
        try Data(#"{"owner": "app"}"#.utf8).write(to: pgdata.deletingLastPathComponent().appendingPathComponent("db.owner.json"))
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let source = folder.appendingPathComponent("postgres.c")
        try Data("""
        #include <signal.h>
        #include <stdlib.h>
        #include <unistd.h>
        int main(int count, char **words) {
            pid_t server = getpid();
            if (getenv("\(OwnedProcess.marker)")) signal(SIGINT, SIG_IGN);
            if (count > 1 && fork() == 0) {
                while (getppid() == server) usleep(10000);
                usleep(500000);
                return 0;
            }
            sleep(120);
            return 0;
        }

        """.utf8).write(to: source)
        let compile = Process()
        compile.executableURL = URL(fileURLWithPath: "/usr/bin/xcrun")
        compile.arguments = ["clang", "-o", folder.appendingPathComponent("postgres").path, source.path]
        try compile.runWithoutTestSockets()
        try await compile.reap()
        try #require(compile.terminationStatus == 0)
        process.executableURL = folder.appendingPathComponent("postgres")
        process.arguments = arguments
        if let environment { process.environment = environment }
        try process.runWithoutTestSockets()
        do {
            let started = try #require(OwnedProcess.read(process.processIdentifier)?.seconds, "the server did not stay up")
            try Data("\(process.processIdentifier)\n\(pgdata.path)\n\(started)\n".utf8).write(to: pgdata.appendingPathComponent("postmaster.pid"))
        } catch { process.discard(); throw error }
    }
    func end() async throws { process.terminate(); try await process.reap() }
}

@Test func theAppsDatabaseServedFromOutsideTheAppIsReportedAsInUseAndLeftRunning() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let server = try await FakeServer.foreign(fixture)
    defer { server.process.discard() }
    let host = fixture.host()
    await #expect(throws: HostProblem.databaseInUse) { try await host.start() }
    let problem = await host.problem
    let state = await host.state
    #expect(problem == .databaseInUse && state == .needsAttention)
    #expect(server.process.isRunning, "the other program's server is not the app's to stop")
    #expect(!FileManager.default.fileExists(atPath: fixture.data.appendingPathComponent("engine-ready").path))
    try await host.stop()
}

@Test func aServerFromOutsideTheAppDuringBackoffStopsTheRetriesAndKeepsItsReason() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock, healthy: true)
    try await host.start()
    do {
        try await fixture.waitForEngine()
        try await host.check()
        let engine = try OwnedProcess.marked(fixture.token())
        for process in engine { try process.signal(SIGKILL) }
        while engine.contains(where: \.isAlive) { try await Task.sleep(for: .milliseconds(10)) }
        guard try await eventually({
            try await host.check()
            if case .backingOff = await host.state { return true }
            return false
        }) else { Issue.record("the host did not back off"); try await host.stop(); return }
        let server = try await FakeServer.foreign(fixture)
        defer { server.process.discard() }
        clock.advance(60)
        try await host.check()
        let problem = await host.problem
        let state = await host.state
        #expect(problem == .databaseInUse && state == .needsAttention)
        #expect(server.process.isRunning, "the other program's server is not the app's to stop")
        clock.advance(60)
        try await host.check()
        #expect(await host.state == .needsAttention, "no further retry while the database is in use")
        // Quitting stops what is the app's and leaves the other program's server running.
        try await host.stop()
        #expect(await host.state == .stopped)
        #expect(server.process.isRunning, "quitting does not stop the other program's server")
        #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
    } catch { try? await host.stop(); throw error }
}

@Test func aTakenPortStartsNothingNamesItsHolderAndAnotherPortStartsTheEngineThere() async throws {
    let listener = try Listener(port: try quietPort())
    defer { listener.close() }
    let script = "import os,pathlib,time\nhome = pathlib.Path.home() / '.roleband'\n(home / 'engine-port').write_text(os.environ['ROLEBAND_API_PORT'])\n(home / 'engine-ready').write_text(os.environ['ROLEBAND_ENGINE_OWNER'])\ntime.sleep(3600)\n"
    let fixture = try await HostFixture(script: script, port: listener.port)
    defer { fixture.remove() }
    let host = fixture.host()
    await #expect(throws: HostProblem.portInUse) { try await host.start() }
    let problem = await host.problem
    let state = await host.state
    #expect(problem == .portInUse && state == .needsAttention)
    let conflict = try #require(await host.portConflict)
    #expect(conflict.port == listener.port && conflict.holder == EnginePort.name(getpid()))
    #expect(!FileManager.default.fileExists(atPath: fixture.data.appendingPathComponent("engine-ready").path), "no engine on a taken port")
    #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
    let suggestion = try #require(conflict.suggestion)
    do {
        // The conflict's own look at the suggested port can keep it for a moment, as `onceLetGo` says, so a
        // refusal is tried again. Each try moves the port anew: the first start after a move must work.
        let started = try await onceLetGo {
            let moved = try await host.use(port: suggestion)
            #expect(moved.apiOrigin == "http://127.0.0.1:\(suggestion)" && moved.instance == fixture.configuration.installation.instance)
            let cleared = await host.problem
            let gone = await host.portConflict
            #expect(cleared == nil && gone == nil)
            do { try await host.start(); return true } catch HostProblem.portInUse { return false }
        }
        #expect(started)
        try await fixture.waitForEngine()
        #expect(String(decoding: try await fixture.waitFor("engine-port"), as: UTF8.self) == String(suggestion))
        // A running engine keeps its port: moving waits for a stop.
        await #expect(throws: HostProblem.invalidConfiguration) { try await host.use(port: suggestion + 1) }
        try await host.stop()
    } catch { try? await host.stop(); throw error }
}

@Test func aPortTakenDuringBackoffStopsTheRetriesAndSaysWhy() async throws {
    let fixture = try await HostFixture(port: try quietPort())
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock, healthy: true)
    try await host.start()
    do {
        try await fixture.waitForEngine()
        try await host.check()
        let engine = try OwnedProcess.marked(fixture.token())
        for process in engine { try process.signal(SIGKILL) }
        while engine.contains(where: \.isAlive) { try await Task.sleep(for: .milliseconds(10)) }
        guard try await eventually({
            try await host.check()
            if case .backingOff = await host.state { return true }
            return false
        }) else { Issue.record("the host did not back off"); try await host.stop(); return }
        let listener = try Listener(port: fixture.configuration.port)
        defer { listener.close() }
        clock.advance(60)
        try await host.check()
        let problem = await host.problem
        let state = await host.state
        #expect(problem == .portInUse && state == .needsAttention)
        clock.advance(60)
        try await host.check()
        #expect(await host.state == .needsAttention, "no further retry while the port is taken")
        try await host.stop()
    } catch { try? await host.stop(); throw error }
}

@Test func theEngineStartsOnItsOwnOnceAnotherProgramLetsGoOfTheDatabase() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock, healthy: true)
    let server = try await FakeServer.foreign(fixture)
    do {
        await #expect(throws: HostProblem.databaseInUse) { try await host.start() }
        clock.advance(EngineHost.inUseRecheck)
        try await host.check()
        #expect(await host.state == .needsAttention && server.process.isRunning, "still held: nothing starts or stops")
        #expect(await host.problem == .databaseInUse)
        try await server.end()
        clock.advance(1)
        try await host.check()
        #expect(await host.state == .needsAttention, "it looks again only every few seconds")
        clock.advance(EngineHost.inUseRecheck)
        try await host.check()
        #expect(await host.problem == nil)
        try await fixture.waitForEngine()
        try await host.check()
        #expect(await host.state == .running, "the same host runs the engine, with no relaunch")
        try await host.stop()
    } catch {
        server.process.discard()
        try? await host.stop()
        throw error
    }
}

@Test func monitoringContinuesAfterAnInUseRefusalAndStartsTheEngineWithNoCall() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock, healthy: true, automatic: true)
    let server = try await FakeServer.foreign(fixture)
    do {
        await #expect(throws: HostProblem.databaseInUse) { try await host.start() }
        try await server.end()
        clock.advance(EngineHost.inUseRecheck)
        // Nothing here calls check(): only the host's own monitoring can start the engine.
        #expect(try await eventually { await host.state == .running })
        try await host.stop()
    } catch {
        server.process.discard()
        try? await host.stop()
        throw error
    }
}

@Test func crashDiagnosticsReadOnlyBoundedLogTails() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    try FileManager.default.createDirectory(at: fixture.configuration.log.deletingLastPathComponent(), withIntermediateDirectories: true)
    try Data((String(repeating: "old line\n", count: 100000) + "last useful error\n").utf8).write(to: fixture.configuration.log)
    let host = fixture.host()
    let lines = await host.diagnosticLines()
    #expect(lines.contains("last useful error"))
    #expect(lines.split(separator: "\n").count == 41)
    #expect(lines.utf8.count < 16384)
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["ROLEBAND_HOST_TEST_RESOURCES"] != nil,
               "Requires an assembled standalone bundle for the real supervisor and API test"))
func bundledSupervisorServesVerifiedStatusAndQuitLeavesNoEngineProcesses() async throws {
    let resources = URL(fileURLWithPath: try #require(ProcessInfo.processInfo.environment["ROLEBAND_HOST_TEST_RESOURCES"]))
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.withoutEscapingSlashes]
    func literal(_ path: URL) throws -> String { String(decoding: try encoder.encode(path.path), as: UTF8.self) }
    // This engine really listens, so it gets a port no other test of the file uses.
    let port = try quietPort()
    let fixture = try await HostFixture(script: """
    import os, runpy, sys
    sys.dont_write_bytecode = True
    os.environ['ROLEBAND_SEARCH_WARM_MODEL_ON_STARTUP'] = '0'
    sys.argv.append('--dry-run-network')
    runpy.run_path(\(try literal(resources.appendingPathComponent("engine/packaged.py"))), run_name='__main__')
    """, port: port)
    defer { fixture.remove() }
    try FileManager.default.removeItem(at: fixture.configuration.python)
    try FileManager.default.createSymbolicLink(at: fixture.configuration.python, withDestinationURL: resources.appendingPathComponent("python/bin/python3.12"))
    try FileManager.default.createDirectory(at: fixture.configuration.log.deletingLastPathComponent(), withIntermediateDirectories: true)
    let initialize = """
    import pathlib, sys
    sys.dont_write_bytecode = True
    sys.path.insert(0, \(try literal(resources.appendingPathComponent("engine"))))
    from alembic import command
    from alembic.config import Config
    config = Config(\(try literal(resources.appendingPathComponent("engine/alembic.ini"))))
    config.set_main_option('script_location', \(try literal(resources.appendingPathComponent("engine/alembic"))))
    command.upgrade(config, 'head')
    (pathlib.Path.home() / '.roleband/migrated').write_text('ready')
    """
    let bundle = try #require(Bundle(url: resources.deletingLastPathComponent().deletingLastPathComponent()))
    let installation = try Installation.owned(bundle: bundle, port: port)
    let configuration = try HostConfiguration(resources: fixture.configuration.resources, home: fixture.configuration.home, installation: installation)
    let host = EngineHost(configuration: configuration, now: { ProcessInfo.processInfo.systemUptime }, readStatus: StatusClient.read, automatic: false)
    do {
        let setup = try OwnedChild(executable: configuration.python, arguments: ["-I", "-c", initialize],
                                   environment: configuration.environment(token: UUID().uuidString), log: configuration.log)
        let setupDeadline = ProcessInfo.processInfo.systemUptime + 30
        while setup.running() && ProcessInfo.processInfo.systemUptime < setupDeadline { try await Task.sleep(for: .milliseconds(10)) }
        #expect(!setup.running())
        _ = try await fixture.waitFor("migrated")
        try await host.start()
        let deadline = ProcessInfo.processInfo.systemUptime + 20
        while await host.state != .running && ProcessInfo.processInfo.systemUptime < deadline {
            try await host.check()
            try await Task.sleep(for: .milliseconds(100))
        }
        let diagnostics = await host.diagnosticLines()
        if await host.state != .running {
            let bytes = try await LocalHTTP.read(URLRequest(url: installation.target().url))
            let reply = try JSONSerialization.jsonObject(with: bytes) as! [String: Any]
            print("expected identity: \(installation); received: \(String(describing: reply["launcher"]))")
        }
        #expect(await host.state == .running, Comment(rawValue: diagnostics))
        let reply = try await StatusClient.read(installation)
        #expect(reply.installation == installation)
        let token = try fixture.token()
        try await host.stop()
        #expect(try OwnedProcess.marked(token).isEmpty)
        #expect(LaunchMode.runningServer(configuration.pgdata) == nil)
    } catch { try? await host.stop(); throw error }
}

@Test func aStartAskedForByWorkAQuitCancelledStartsNothing() async throws {
    // A quit cancels the port move before it stops the engine. A start that reaches the host after
    // that cancellation starts nothing, so the quit's stop cannot be followed by a running engine.
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let host = fixture.host()
    let move = Task {
        withUnsafeCurrentTask { $0?.cancel() }
        try await host.start()
    }
    await #expect(throws: CancellationError.self) { try await move.value }
    #expect(await host.state == .stopped)
    #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path), "no engine was launched")
    try await host.stop()
}

@Test func repeatedStartAndStopAreIdempotentAndReleaseOwnershipForTheNextHost() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let host = fixture.host()
    try await host.start()
    do {
        let token = try fixture.token()
        try await host.start()
        #expect(try fixture.token() == token)
        try await host.stop()
        try await host.stop()
        let next = fixture.host()
        try await next.start()
        try await next.stop()
    } catch { try? await host.stop(); throw error }
}

@Test func aCopyOfTheOwnershipLockInAProgramBeingStartedDoesNotKeepTheNextHostOut() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let host = fixture.host()
    try await host.start()
    do {
        // Until it runs, a program being started holds a copy of every open file, as this one is held.
        let lock = fixture.configuration.record.deletingLastPathComponent().appendingPathComponent("owned-engine.lock")
        var info = stat()
        try #require(stat(lock.path, &info) == 0)
        let held = try #require((0..<getdtablesize()).first { descriptor in
            var other = stat()
            return fstat(descriptor, &other) == 0 && other.st_dev == info.st_dev && other.st_ino == info.st_ino
        })
        let copy = fcntl(held, F_DUPFD_CLOEXEC, 0)
        try #require(copy >= 0)
        defer { close(copy) }
        await #expect(throws: HostProblem.alreadyOwned) { try await fixture.host().start() }
        try await host.stop()
        let next = fixture.host()
        try await next.start()
        try await next.stop()
    } catch { try? await host.stop(); throw error }
}

@Test func aStopThatRunsLongAfterItsDeadlineStillGivesTheKilledEngineTimeToGo() async throws {
    // The negative grace is a busy Mac: the stop gets to run only well after its deadline and all the
    // time a killed engine is given. The kill it sends then still counts from when it is sent.
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let host = fixture.host(grace: -30)
    try await host.start()
    let token = try fixture.token()
    try await host.stop()
    #expect(await host.state == .stopped)
    #expect(try OwnedProcess.marked(token).isEmpty)
}

@Test func aJobFirstSeenLongAfterTheKillIsKilledToo() async throws {
    // The watcher does not carry the engine's mark, and starts a marked job once the engine is gone. The
    // looks lie further apart than a killed process is given, as on a busy Mac, so the job is first seen
    // when the engine's own time is over.
    let fixture = try await HostFixture(script: """
    import os, pathlib, subprocess, sys, time
    folder = pathlib.Path.home() / '.roleband'
    token = os.environ['ROLEBAND_ENGINE_OWNER']
    watcher = '''
    import os, pathlib, subprocess, sys, time
    engine, token, note = int(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
    print('watching', flush=True)
    while os.getppid() == engine: time.sleep(0.01)
    subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(3600)'], start_new_session=True,
                     env=dict(os.environ, ROLEBAND_ENGINE_OWNER=token), stdout=subprocess.DEVNULL)
    note.write_text('started')
    '''
    unmarked = {name: value for name, value in os.environ.items() if name != 'ROLEBAND_ENGINE_OWNER'}
    started = subprocess.Popen([sys.executable, '-I', '-c', watcher, str(os.getpid()), token, str(folder / 'late-job')],
                               start_new_session=True, env=unmarked, stdout=subprocess.PIPE)
    started.stdout.readline()
    (folder / 'engine-ready').write_text(token)
    time.sleep(3600)
    """)
    defer { fixture.remove() }
    let host = fixture.host(grace: -30, stopInterval: .milliseconds(2200))
    try await host.start()
    try await fixture.waitForEngine()
    let token = try fixture.token()
    var failure: (any Error)?
    do { try await host.stop() } catch { failure = error }
    _ = try await fixture.waitFor("late-job")
    #expect(try OwnedProcess.marked(token).isEmpty, "the late job was killed")
    #expect(failure == nil)
}

@Test(arguments: [false, true])
func aServerKilledLongAfterItsDeadlineIsGivenTimeToGoAndSoAreItsOwnProcesses(lingering: Bool) async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    // The negative grace is a busy Mac, as in the engine's own late stop.
    let host = fixture.host(grace: -30)
    try await host.start()
    do {
        try await fixture.waitForEngine()
        let token = try fixture.token()
        let server = try await FakeServer.owned(fixture, token: token, lingering: lingering)
        defer { server.process.discard() }
        #expect(try await eventually { try OwnedProcess.marked(token).count == (lingering ? 3 : 2) })
        try await host.stop()
        #expect(OwnedProcess.read(server.process.processIdentifier) == nil)
        #expect(try OwnedProcess.marked(token).isEmpty)
        #expect(!FileManager.default.fileExists(atPath: fixture.configuration.record.path))
    } catch { try? await host.stop(); throw error }
}

@Test func aReusedPidOrForeignProcessGroupNeverReceivesASignal() throws {
    let own = try #require(OwnedProcess.read(getpid()))
    let stale = OwnedProcess(pid: own.pid, group: own.group, seconds: own.seconds - 1, microseconds: own.microseconds)
    try stale.signal(SIGTERM, group: true)
    #expect(own.isAlive)
    #expect(throws: HostProblem.processInspection) { try own.signal(SIGTERM, group: true) }
}

@Test func anInvalidRecoveryRecordCannotBeBypassedByRetryingOrKeepTheOwnershipLock() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    try FileManager.default.createDirectory(at: fixture.configuration.record.deletingLastPathComponent(), withIntermediateDirectories: true)
    let bytes = Data("{\"token\":\"not-a-process-owner\"}".utf8)
    try bytes.write(to: fixture.configuration.record)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fixture.configuration.record.path)
    let host = fixture.host()
    for _ in 0..<2 {
        await #expect(throws: HostProblem.processInspection) { try await host.start() }
    }
    let second = fixture.host()
    await #expect(throws: HostProblem.processInspection) { try await second.start() }
    try await host.stop()
    #expect(try Data(contentsOf: fixture.configuration.record) == bytes)
}

private actor HealthSequence {
    var answers = [true, false, false, true, false, false, false]
    func next(_ installation: Installation) throws -> VerifiedStatus {
        guard answers.removeFirst() else { throw ConnectionProblem.unavailable }
        var identity = try JSONSerialization.jsonObject(with: JSONEncoder().encode(installation)) as! [String: Any]
        identity["status"] = ["observed_at": "2026-10-29T12:00:00Z", "activity": "idle", "attention": [], "model": "ready"]
        return try StatusClient.decode(JSONSerialization.data(withJSONObject: ["db": "ok", "launcher": identity]),
                                       status: 200, installation: installation)
    }
}

@Test func aRunningEngineRequiresThreeConsecutiveFailedHealthReadsBeforeRestarting() async throws {
    let fixture = try await HostFixture()
    defer { fixture.remove() }
    let health = HealthSequence()
    let host = EngineHost(configuration: fixture.configuration, now: { 0 }, readStatus: { try await health.next($0) }, automatic: false)
    try await host.start()
    do {
        for _ in 0..<6 {
            try await host.check()
            #expect(await host.state == .running)
        }
        try await host.check()
        #expect(await host.state == .backingOff(until: 1))
        #expect(await host.lastFailure == "engine_unhealthy")
    } catch { try? await host.stop(); throw error }
    try await host.stop()
}

@Test func waitingForAnEngineFileSkipsTheMomentItIsCreatedEmpty() async throws {
    let fixture = try await HostFixture(); defer { fixture.remove() }
    try FileManager.default.createDirectory(at: fixture.data, withIntermediateDirectories: true)
    let file = fixture.data.appendingPathComponent("ready.json")
    try Data().write(to: file)
    let writer = Task {
        try await Task.sleep(for: .milliseconds(100))
        try Data("{\"job\": 1}".utf8).write(to: file)
    }
    #expect(try await fixture.waitFor("ready.json") == Data("{\"job\": 1}".utf8))
    try await writer.value
}

@Test func theEngineStartsOnItsOwnOnceAnotherProgramLetsGoOfThePort() async throws {
    let listener = try Listener(port: try quietPort())
    var holding = true
    defer { if holding { listener.close() } }
    let fixture = try await HostFixture(port: listener.port)
    defer { fixture.remove() }
    let clock = HostClock()
    let host = fixture.host(clock: clock, healthy: true, automatic: true)
    do {
        await #expect(throws: HostProblem.portInUse) { try await host.start() }
        clock.advance(EngineHost.inUseRecheck)
        try await host.check()
        #expect(await host.state == .needsAttention && !FileManager.default.fileExists(atPath: fixture.configuration.record.path),
                "still held: nothing starts")
        #expect(await host.problem == .portInUse)
        listener.close()
        holding = false
        clock.advance(1)
        try await host.check()
        #expect(await host.state == .needsAttention, "it looks again only every few seconds")
        // Nothing here calls check() again: only the host's own monitoring can start the engine. A program
        // another test is starting can hold the port at the first look, so there is time for two more.
        var started = false
        for _ in 0..<3 where !started {
            clock.advance(EngineHost.inUseRecheck)
            started = try await eventually(within: patience / 3) { await host.state == .running }
        }
        #expect(started)
        let problem = await host.problem
        let conflict = await host.portConflict
        #expect(problem == nil && conflict == nil)
        try await host.stop()
    } catch {
        try? await host.stop()
        throw error
    }
}
