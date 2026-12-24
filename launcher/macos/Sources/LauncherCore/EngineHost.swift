import Darwin
import Foundation

public enum HostProblem: Error, Equatable, Sendable {
    case sourceInstallation, databaseOwnedElsewhere, databaseInUse, alreadyOwned, invalidConfiguration, processInspection, stopFailed
    /// Another program listens on the engine's port; `EngineHost.portConflict` says which and offers another.
    case portInUse
}

public enum HostState: Equatable, Sendable {
    case stopped, starting, running
    case backingOff(until: TimeInterval)
    case needsAttention
}

public struct HostConfiguration: Sendable {
    public let resources: URL
    public let home: URL
    public let installation: Installation
    public let port: Int
    var data: URL { HomeLayout(home).data }
    var pgdata: URL { HomeLayout(home).database }
    var record: URL { data.appendingPathComponent("launcher/owned-engine.json") }
    var python: URL { resources.appendingPathComponent("python/bin/python3.12") }
    var bootstrap: URL { resources.appendingPathComponent("engine/packaged.py") }
    var log: URL { data.appendingPathComponent("logs/owned-engine.log") }

    public init(resources: URL, home: URL, installation: Installation) throws {
        let target = try installation.target()
        guard target.url.host == "127.0.0.1", let port = target.url.port, (1...65535).contains(port),
              resources.lastPathComponent == "Resources",
              resources.deletingLastPathComponent().lastPathComponent == "Contents" else {
            throw HostProblem.invalidConfiguration
        }
        self.resources = resources
        self.home = home
        self.installation = installation
        self.port = port
    }

    func environment(token: String) -> [String: String] {
        ["HOME": home.path, "PATH": "\(resources.appendingPathComponent("python/bin").path):/usr/bin:/bin:/usr/sbin:/sbin",
         "LANG": "en_US.UTF-8", "ROLEBAND_PACKAGED": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PYTHONUNBUFFERED": "1",
         "ROLEBAND_DATABASE_URL": "", "ROLEBAND_DB_EMBEDDED": "true", "ROLEBAND_PGDATA": pgdata.path,
         "ROLEBAND_API_HOST": "127.0.0.1", "ROLEBAND_API_PORT": String(port),
         EngineAlerts.variable: EngineAlerts.folder(data).path, OwnedProcess.marker: token]
    }
}

/// Owns only a packaged engine. The caller supplies the verified status identity and decides
/// when to start; polling and crash recovery continue until `stop()` completes.
public actor EngineHost {
    public private(set) var state: HostState = .stopped
    public private(set) var lastFailure: String?
    /// The refusal behind `needsAttention`, when it was one, so the panel can say what to do.
    public private(set) var problem: HostProblem?
    public private(set) var preparation: EnginePreparation?
    /// What holds the engine's port, while `problem` is `portInUse`.
    public private(set) var portConflict: PortConflict?
    /// Changes only through `use(port:)`, while no engine runs.
    private var configuration: HostConfiguration
    private let now: @Sendable () -> TimeInterval
    private let readHealth: @Sendable (Installation) async throws -> EngineHealth
    private let automatic: Bool
    private let grace: TimeInterval
    private let monitorInterval: Duration
    /// How long a stop waits between looks at what still runs.
    private let stopInterval: Duration
    private var monitor: Task<Void, Never>?
    private var operation: Task<Void, Error>?
    private var child: OwnedChild?
    private var token: String?
    private var lock: Int32 = -1
    private var startedAt: TimeInterval = 0
    private var failures = 0
    private var restarts: [TimeInterval] = []
    private var attentionAt: TimeInterval = 0
    /// How often a database or port held by another program is looked at again.
    static let inUseRecheck: TimeInterval = 5
    /// How long a killed process may take to go before a stop has failed.
    private static let killWait: TimeInterval = 2
    /// How long a stop goes on killing processes that keep appearing.
    private static let killLimit: TimeInterval = 10

    deinit {
        monitor?.cancel()
        if lock >= 0 { flock(lock, LOCK_UN); close(lock) }
    }

    public init(configuration: HostConfiguration) {
        self.init(configuration: configuration, now: { ProcessInfo.processInfo.systemUptime }, readHealth: EngineHealthClient.read)
    }

    init(configuration: HostConfiguration, now: @escaping @Sendable () -> TimeInterval,
         readStatus: @escaping @Sendable (Installation) async throws -> VerifiedStatus,
         automatic: Bool = true, stopGrace: TimeInterval = 10, monitorInterval: Duration = .seconds(3),
         stopInterval: Duration = .milliseconds(25)) {
        self.init(configuration: configuration, now: now, readHealth: {
            _ = try await readStatus($0)
            return EngineHealth()
        }, automatic: automatic, stopGrace: stopGrace, monitorInterval: monitorInterval, stopInterval: stopInterval)
    }

    init(configuration: HostConfiguration, now: @escaping @Sendable () -> TimeInterval,
         readHealth: @escaping @Sendable (Installation) async throws -> EngineHealth,
         automatic: Bool = true, stopGrace: TimeInterval = 10, monitorInterval: Duration = .seconds(3),
         stopInterval: Duration = .milliseconds(25)) {
        self.configuration = configuration
        self.now = now
        self.readHealth = readHealth
        self.automatic = automatic
        self.grace = stopGrace
        self.monitorInterval = monitorInterval
        self.stopInterval = stopInterval
    }

    /// A caller cancelled before this reaches the host starts nothing. A quit cancels the work that
    /// asked for a start before it stops the engine, so a start that arrives after the quit's stop
    /// throws here, and one that arrived first is queued ahead of the stop.
    public func start() async throws {
        try Task.checkCancellation()
        try await serial { try await self.begin() }
    }

    public func stop() async throws {
        monitor?.cancel()
        monitor = nil
        try await serial {
            await self.endMonitoring()
            do {
                try await self.cleanUp()
                await self.didStop()
            } catch {
                await self.attention(error)
                throw error
            }
        }
    }

    public func restart() async throws {
        try await stop()
        try await start()
    }

    /// Serves the next engine on `port`, and returns its identity. Only while no engine runs:
    /// the caller stops it first and starts it after.
    public func use(port: Int) async throws -> Installation {
        try await serial { try await self.reconfigure(port: port) }
        return configuration.installation
    }

    private func reconfigure(port: Int) throws {
        guard EnginePort.usable(port), state == .stopped || state == .needsAttention, child == nil else {
            throw HostProblem.invalidConfiguration
        }
        let installation = try configuration.installation.on(port: port)
        configuration = try HostConfiguration(resources: configuration.resources, home: configuration.home, installation: installation)
        if problem == .portInUse { problem = nil }
        portConflict = nil
    }

    /// Stops what an earlier owner of this database left running and releases ownership,
    /// starting nothing. A live owner keeps its lock, so this refuses rather than races it.
    public func reclaim() async throws {
        try await serial {
            do {
                try await self.claim()
                try await self.cleanUp()
                await self.didStop()
            } catch {
                await self.release()
                throw error
            }
        }
    }

    /// Bounded tails stay available after a crash loop, without loading whole logs.
    public func diagnosticLines() -> String {
        ["owned-engine", "supervisor", "api"].compactMap { name -> String? in
            let url = configuration.data.appendingPathComponent("logs/\(name).log")
            guard let file = try? FileHandle(forReadingFrom: url) else { return nil }
            defer { try? file.close() }
            guard let size = try? file.seekToEnd() else { return nil }
            try? file.seek(toOffset: size > 16384 ? size - 16384 : 0)
            guard let bytes = try? file.read(upToCount: 16384) else { return nil }
            return "\(name):\n" + String(decoding: bytes, as: UTF8.self).split(separator: "\n").suffix(40).joined(separator: "\n")
        }.joined(separator: "\n")
    }

    private func serial(_ body: @escaping @Sendable () async throws -> Void) async throws {
        let previous = operation
        let next = Task {
            _ = try? await previous?.value
            try await body()
        }
        operation = next
        try await next.value
    }

    private func begin() async throws {
        guard state == .stopped || state == .needsAttention else { return }
        do {
            try claim()
            try await cleanUp()
            restarts = []
            lastFailure = nil
            problem = nil
            try launch()
            if automatic { startMonitoring() }
        } catch {
            attention(error)
            // Monitoring goes on while another program holds the database or the port, so the engine
            // starts once it lets go.
            if automatic, let held = error as? HostProblem, held == .databaseInUse || held == .portInUse, monitor == nil {
                startMonitoring()
            }
            throw error
        }
    }

    private func startMonitoring() {
        monitor?.cancel()
        let interval = monitorInterval
        monitor = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: interval) } catch { return }
                guard !Task.isCancelled else { return }
                try? await self?.check()
            }
        }
    }

    private func ownedMode(_ app: URL) throws -> LaunchMode {
        let mode = LaunchMode.decide(bundle: app, home: configuration.home)
        if mode == .databaseOwnedElsewhere { throw HostProblem.databaseOwnedElsewhere }
        if mode == .databaseInUse { throw HostProblem.databaseInUse }
        return mode
    }

    private func claim() throws {
        let app = configuration.resources.deletingLastPathComponent().deletingLastPathComponent()
        guard case .owned = try ownedMode(app) else { throw HostProblem.sourceInstallation }
        if lock >= 0 { return }
        let directory = configuration.record.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let fd = open(directory.appendingPathComponent("owned-engine.lock").path, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0o600)
        guard fd >= 0 else { throw HostProblem.alreadyOwned }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { close(fd); throw HostProblem.alreadyOwned }
        lock = fd
        var accepted = false
        defer { if !accepted { release() } }
        if FileManager.default.fileExists(atPath: configuration.record.path) {
            let attributes = try FileManager.default.attributesOfItem(atPath: configuration.record.path)
            guard attributes[.type] as? FileAttributeType == .typeRegular,
                  (attributes[.ownerAccountID] as? NSNumber)?.uint32Value == getuid(),
                  let mode = attributes[.posixPermissions] as? NSNumber, mode.intValue & 0o077 == 0,
                  ((attributes[.size] as? NSNumber)?.intValue ?? Int.max) < 8192,
                  let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: configuration.record)) as? [String: String],
                  let saved = raw["token"], UUID(uuidString: saved) != nil else { throw HostProblem.processInspection }
            token = saved
        }
        accepted = true
    }

    private func launch() throws {
        // Recheck discovery after cleanup: a source install may have appeared while it waited.
        let app = configuration.resources.deletingLastPathComponent().deletingLastPathComponent()
        guard case .owned(leftover: nil) = try ownedMode(app) else { throw HostProblem.sourceInstallation }
        // Checked after cleanup, so the app's own earlier engine no longer holds the port. An engine
        // started on a taken port would only fail to listen, retrying behind a vague state.
        guard EnginePort.isFree(configuration.port) else {
            portConflict = PortConflict.find(configuration.port)
            throw HostProblem.portInUse
        }
        portConflict = nil
        try FileManager.default.createDirectory(at: configuration.log.deletingLastPathComponent(), withIntermediateDirectories: true,
                                               attributes: [.posixPermissions: 0o700])
        if let size = try? FileManager.default.attributesOfItem(atPath: configuration.log.path)[.size] as? NSNumber, size.intValue > 10_000_000 {
            let rotated = configuration.log.appendingPathExtension("1")
            try? FileManager.default.removeItem(at: rotated)
            try FileManager.default.moveItem(at: configuration.log, to: rotated)
        }
        let made = UUID().uuidString
        // Persist before spawning, so even a crash between spawn and return is recoverable.
        let partial = configuration.record.deletingLastPathComponent().appendingPathComponent(".engine-\(made)")
        defer { try? FileManager.default.removeItem(at: partial) }
        guard FileManager.default.createFile(atPath: partial.path, contents: try JSONSerialization.data(withJSONObject: ["token": made]),
                                            attributes: [.posixPermissions: 0o600]),
              rename(partial.path, configuration.record.path) == 0 else { throw HostProblem.invalidConfiguration }
        token = made
        child = try OwnedChild(executable: configuration.python,
                               arguments: ["-I", configuration.bootstrap.path, "supervisor", "run"],
                               environment: configuration.environment(token: made), log: configuration.log,
                               directory: configuration.bootstrap.deletingLastPathComponent())
        startedAt = now()
        preparation = nil
        failures = 0
        state = .starting
    }

    func check() async throws {
        try await serial { try await self.look() }
    }

    private func look() async throws {
        switch state {
        case .backingOff(let until):
            guard now() >= until else { return }
            restarts.removeAll { now() - $0 >= 600 }
            guard restarts.count < 3 else { state = .needsAttention; return }
            restarts.append(now())
            do { try launch() } catch let problem as HostProblem where problem == .databaseInUse || problem == .portInUse {
                // Another program serves the database or holds the port: a retry cannot start, so wait for the person.
                attention(problem)
            } catch { try await failed(String(describing: error)) }
        case .starting, .running:
            guard child?.running() == true else { try await failed("engine_exited"); return }
            do {
                let health = try await readHealth(configuration.installation)
                preparation = health.preparation
                failures = 0
                if health.failed {
                    lastFailure = "preparation_failed"
                    state = .needsAttention
                } else if health.ready { state = .running }
                else {
                    // A correctly identified child answers while initial migrations run.
                    state = .starting
                    startedAt = now()
                }
            } catch {
                failures += 1
                if (state == .starting && now() - startedAt >= 60) || (state == .running && failures >= 3) {
                    try await failed("engine_unhealthy")
                }
            }
        case .needsAttention:
            // Held by another program: every few seconds, decide again as at launch and start once it is free.
            guard problem == .databaseInUse || problem == .portInUse, now() - attentionAt >= Self.inUseRecheck else { return }
            do { try await begin() } catch let held as HostProblem where held == .databaseInUse || held == .portInUse { return }
        case .stopped: return
        }
    }

    private func failed(_ reason: String) async throws {
        lastFailure = reason
        problem = nil
        do { try await cleanUp() } catch { attention(error); throw error }
        restarts.removeAll { now() - $0 >= 600 }
        state = restarts.count >= 3 ? .needsAttention : .backingOff(until: now() + pow(2, Double(restarts.count)))
    }

    private func cleanUp() async throws {
        guard lock >= 0 else { return }
        if let token {
            // Jobs and pg_ctl create new sessions. The inherited marker finds those groups
            // even when their original supervisor has died and their parent is now launchd.
            let deadline = ProcessInfo.processInfo.systemUptime + grace
            var emptyLooks = 0
            var terminated = Set<pid_t>()
            var killed: [OwnedProcess: TimeInterval] = [:]
            var firstKill: TimeInterval?
            while true {
                let lookedAt = ProcessInfo.processInfo.systemUptime
                let running = child?.running() == true
                var services = try OwnedProcess.marked(token).filter { !$0.isPostgres }
                // The child is ours even during exec, when the kernel can briefly withhold argv.
                if running, let process = child?.identity, process.isAlive, !services.contains(process) { services.append(process) }
                emptyLooks = services.isEmpty && !running ? emptyLooks + 1 : 0
                if emptyLooks >= 2 { break }
                if lookedAt < deadline {
                    for process in services where terminated.insert(process.group).inserted { try process.signal(SIGTERM, group: true) }
                } else {
                    // Each process's time counts from its own kill to a look made after it: on a busy Mac this
                    // loop can resume long past the deadline, and a job can be first seen then.
                    let failed = services.contains { process in killed[process].map { lookedAt > $0 + Self.killWait } ?? false }
                        || firstKill.map { lookedAt > $0 + Self.killLimit } ?? false
                    for process in services { try process.signal(SIGKILL, group: true) }
                    let sentAt = ProcessInfo.processInfo.systemUptime
                    for process in services where killed[process] == nil { killed[process] = sentAt }
                    firstKill = firstKill ?? sentAt
                    // Thrown only after the kill, so a stop that fails still leaves nothing unsignalled.
                    if failed { throw HostProblem.stopFailed }
                }
                try await Task.sleep(for: stopInterval)
            }
        }
        // PostgreSQL's fast shutdown is SIGINT; SIGTERM is smart shutdown and can wait
        // indefinitely for clients. Its separate session is stopped only after the clients.
        if let pid = LaunchMode.runningServer(configuration.pgdata), let server = OwnedProcess.read(pid), server.isPostgres,
           !(try serverIsAnotherPrograms(pid)) {
            guard server.matchesDatabase(configuration.pgdata) else { throw HostProblem.processInspection }
            try server.signal(SIGINT)
            let deadline = ProcessInfo.processInfo.systemUptime + grace
            var killedAt: TimeInterval?
            while true {
                let lookedAt = ProcessInfo.processInfo.systemUptime
                guard server.isAlive else { break }
                if let killedAt, lookedAt > killedAt + Self.killWait { throw HostProblem.stopFailed }
                if lookedAt >= deadline {
                    try server.signal(SIGKILL)
                    if killedAt == nil { killedAt = ProcessInfo.processInfo.systemUptime }
                }
                try await Task.sleep(for: stopInterval)
            }
        }
        if let token {
            // A killed server's own processes end only once they notice that it is gone.
            var firstLook: TimeInterval?
            while true {
                let lookedAt = ProcessInfo.processInfo.systemUptime
                if try OwnedProcess.marked(token).isEmpty { break }
                if let firstLook, lookedAt > firstLook + Self.killWait { throw HostProblem.stopFailed }
                firstLook = firstLook ?? ProcessInfo.processInfo.systemUptime
                try await Task.sleep(for: stopInterval)
            }
        }
        _ = child?.running()
        child = nil
        if token != nil { try FileManager.default.removeItem(at: configuration.record) }
        token = nil
    }

    /// A server from outside the app on the app's own database belongs to another program: the app
    /// neither stops it nor waits for it, so quitting and backing off still finish. On a database the
    /// app did not record, it is a source installation's, which the app refuses to run beside.
    private func serverIsAnotherPrograms(_ pid: pid_t) throws -> Bool {
        if let path = LaunchMode.executable(pid), LaunchMode.isInsideApp(path) { return false }
        guard LaunchMode.recordedByApp(configuration.pgdata) else { throw HostProblem.sourceInstallation }
        return true
    }

    private func didStop() {
        state = .stopped
        release()
    }

    /// Unlocks before closing: a program being started holds a copy of every open file until it runs,
    /// and a copy of this one would keep the lock from the next owner.
    private func release() {
        if lock >= 0 { flock(lock, LOCK_UN); close(lock); lock = -1 }
    }

    private func endMonitoring() {
        monitor?.cancel()
        monitor = nil
    }

    private func attention(_ error: any Error) {
        lastFailure = String(describing: error)
        problem = error as? HostProblem
        state = .needsAttention
        attentionAt = now()
    }
}
