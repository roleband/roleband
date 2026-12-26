import AppKit
import LauncherCore
import ServiceManagement
import SwiftUI

@MainActor
struct LoginService {
    var state: () -> LoginState
    var setEnabled: (Bool) async throws -> Void
    var openSettings: () -> Void
    /// macOS answers `notFound` for an app that has never registered, ad hoc signed or not,
    /// and `register()` then succeeds, so it is off rather than unavailable.
    static func state(for status: SMAppService.Status) -> LoginState {
        switch status {
        case .enabled: .on
        case .notRegistered, .notFound: .off
        case .requiresApproval: .approval
        @unknown default: .unknown
        }
    }
    static var system: Self {
        Self(state: { state(for: SMAppService.mainApp.status) }, setEnabled: { enabled in
            if enabled { try SMAppService.mainApp.register() }
            else { try await unregisterMainApp() }
        }, openSettings: { SMAppService.openSystemSettingsLoginItems() })
    }
    // SMAppService is not Sendable in every SDK, so it is awaited only off the main actor.
    private nonisolated static func unregisterMainApp() async throws {
        try await SMAppService.mainApp.unregister()
    }
}

/// Everything the model reaches outside itself. Only `live` touches this Mac's registration,
/// preferences, browser and login item; tests build their own.
@MainActor
struct LauncherDependencies {
    var mode: LaunchMode = .attach
    var ownedEngine: OwnedEngineService?
    var registration: URL
    var installation: InstallationSource
    var readStatus: @Sendable (Installation) async throws -> VerifiedStatus = StatusClient.read
    var performScan: @Sendable (ScanAction, Installation, InstallationSource) async throws -> ScanOutcome = ScanClient.perform
    var readSchedule: @Sendable (VerifiedStatus, InstallationSource, String) async throws -> ScheduleState = ScheduleClient.read
    var performPause: @Sendable (PauseAction, Installation, InstallationSource, String) async throws -> ScheduleState = ScheduleClient.perform
    var timezone: @Sendable () -> String = { TimeZone.current.identifier }
    var engine = EngineClient()
    var readNotes: @Sendable (VerifiedStatus, InstallationSource) async throws -> InstalledNotes = ReleaseClient.read
    var launcherVersion: String?
    var openBrowser: (URL) -> Bool
    var preferences: UserDefaults
    var loginService: LoginService
    /// Owned mode only: the engine leaves its alerts for the app that started it.
    var notificationService: NotificationService = .none
    var bundleURL: URL
    var homeURL: URL
    var language: String?
    var updates: LauncherUpdates?
    /// Owned mode only: an app that does not own its engine cannot replace itself.
    var installOperations: UpdateInstallerOperations?
    var updateNotice: UpdateNotice?
    /// Whether the engine may move to a port: no program listens there on any loopback or every address.
    var portFree: @Sendable (Int) -> Bool = EnginePort.isUnused
    /// The startup decision, made again by Try again. Without it the mode never changes.
    var decideMode: (() -> LaunchMode)?
    /// Opens a fresh copy of the app for a changed startup decision, and quits this one.
    var reopen: () -> Void = {}

    /// `port` is the owned engine's; without one it is the person's saved choice.
    static func live(mode: LaunchMode = .attach, bundle: Bundle = .main,
                     home: URL = FileManager.default.homeDirectoryForCurrentUser,
                     port: Int? = nil,
                     preferences: UserDefaults = .standard, language: String? = nil) -> Self {
        let port = port ?? EnginePort.saved(in: preferences)
        let configured = ProcessInfo.processInfo.environment["ROLEBAND_LAUNCHER_REGISTRATION"]
            ?? bundle.object(forInfoDictionaryKey: "RoleBandRegistration") as? String
        let registration = configured.map { URL(fileURLWithPath: $0) } ?? HomeLayout(home).registration
        var dependencies = Self(mode: mode, registration: registration, installation: .registration(registration),
                    launcherVersion: bundle.object(forInfoDictionaryKey: "RoleBandVersion") as? String
                        ?? bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String,
                    openBrowser: { NSWorkspace.shared.open($0) }, preferences: preferences, loginService: .system,
                    bundleURL: bundle.bundleURL, homeURL: home, language: language)
        dependencies.decideMode = { LaunchMode.decide(bundle: bundle.bundleURL, home: home) }
        dependencies.reopen = { AppReopen.request() }
        if case .owned = mode {
            if let configuration = try? HostConfiguration(bundle: bundle, home: home, port: port) {
                let identity = OwnedIdentity(configuration.installation)
                dependencies.installation = identity.source
                dependencies.ownedEngine = .live(configuration, identity: identity)
            } else { dependencies.ownedEngine = .unavailable }
            dependencies.notificationService = .system
            let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
            dependencies.installOperations = .live(installed: bundle.bundleURL, home: home,
                                                   cache: caches.appendingPathComponent("RoleBand"), bundle: bundle)
            if let version = dependencies.launcherVersion {
                dependencies.updateNotice = UpdateNotice.latest(installed: bundle.bundleURL, home: home, version: version)
            }
        }
        return dependencies
    }
}

/// Why a port the person entered was not used.
enum PortRefusal: Equatable {
    /// No port number the engine can listen on.
    case invalid
    /// A port browsers refuse to open.
    case blocked(Int)
    /// Another program listens on it.
    case busy(Int)
    /// The engine could not be moved there; it stays on its port.
    case failed(Int)
    var key: String {
        switch self {
        case .invalid: "panel-port-invalid"
        case .blocked: "panel-port-blocked"
        case .busy: "panel-port-busy"
        case .failed: "panel-port-failed"
        }
    }
    var values: [String: String] {
        switch self {
        case .invalid: [:]
        case .blocked(let port), .busy(let port), .failed(let port): ["port": String(port)]
        }
    }
}

@MainActor
final class LauncherModel: ObservableObject {
    let mode: LaunchMode
    private let ownedEngine: OwnedEngineService?
    @Published private(set) var hostState: HostState?
    @Published private(set) var diagnosticLines = ""
    @Published private(set) var hostProblem: HostProblem?
    @Published private(set) var portConflict: PortConflict?
    /// The port the app's own engine serves on, and Radar's address with it.
    @Published private(set) var enginePort: Int
    /// Why the last port the person entered was not used, or nil.
    @Published private(set) var portRefusal: PortRefusal?
    private let portFree: @Sendable (Int) -> Bool
    /// The free port the panel offers while another program holds the engine's. The engine found
    /// it when its start was refused; it is checked again on each refresh, so a port taken since
    /// is never offered.
    @Published private(set) var portSuggestion: Int?
    @Published private(set) var preparation: EnginePreparation?
    @Published private(set) var setupLoginChoice = true
    var preparationReady: Bool { verified != nil && (ownedEngine == nil || hostState == .running) }
    var preparationFailed: Bool { preparation?.failed == true || hostState == .needsAttention }
    var preparationBytes: String {
        guard let preparation else { return "" }
        let format = ByteCountFormatStyle(style: .file, spellsOutZero: false).locale(copy.locale)
        return preparation.downloadedBytes.formatted(format) + " / " + preparation.totalBytes.formatted(format)
    }
    private var hostMonitor: Task<Void, Never>?
    private var launched = false
    private var shuttingDown = false
    private var shutdownTask: Task<Bool, Never>?
    var attached: Bool { mode == .attach }
    var ownsEngine: Bool { if case .owned = mode { true } else { false } }
    private var permitsActivity: Bool { (attached || ownsEngine) && !shuttingDown }
    private var mayReadStatus: Bool {
        guard permitsActivity else { return false }
        guard ownedEngine != nil else { return true }
        return hostState == .running
    }
    let copy: LauncherCopy
    let updates: LauncherUpdates
    let notifications: LauncherNotifications
    @Published private(set) var verified: VerifiedStatus?
    private(set) var installer: UpdateInstaller?
    @Published private(set) var updateNotice: UpdateNotice?
    @Published var panelTab: PanelTab = .scan
    @Published private(set) var problem: ConnectionProblem?
    @Published private(set) var checking = false
    @Published private(set) var controlBusy = false
    /// The scan request in flight, so the panel can say Sending request or Stop requested.
    @Published private(set) var requestedScan: ScanAction?
    @Published private(set) var controlMessage: String?
    var scanAction: ScanAction? { verified?.scanAction }
    var scanPhase: ScanPhase? { verified.map { ScanPhase.of($0.presentation, picture: $0.scan, requested: requestedScan) } }
    /// The scan picture stands in for the status card while the engine is healthy and has something
    /// to draw: a scan underway, or a finished one. Holds and updates keep the card, which says why.
    var scanPicture: ScanPicture? {
        guard hostTitleKey == nil, !(attached && engineState == .stopped), let verified, let picture = verified.scan,
              let phase = scanPhase else { return nil }
        let status = verified.presentation
        guard status.hold == nil, status.activity != .updating else { return nil }
        return phase == .scanning || phase == .stopping || picture.lastCompanies != nil ? picture : nil
    }
    @Published private(set) var scheduleState: ScheduleState?
    @Published private(set) var scheduleFailed = false
    @Published private(set) var engineState: EngineState?
    @Published private(set) var engineLogDirectory: URL?
    @Published private(set) var installedNotes: InstalledNotes?
    @Published private(set) var notesFailed = false
    @Published private(set) var hasNewRelease = false
    let launcherVersion: String?
    var launcherBehind: Bool {
        guard let current = verified.flatMap({ ReleaseVersion($0.engineVersion) }),
              let local = launcherVersion.flatMap(ReleaseVersion.init) else { return false }
        return local < current
    }
    var mayStartEngine: Bool { ownsEngine && ownedEngine != nil && hostState == .stopped && !shuttingDown }
    var mayRestartEngine: Bool { ownsEngine && ownedEngine != nil && (hostState == .running || hostState == .needsAttention) && !shuttingDown }
    var engineActionKey: String? { mayStartEngine ? "engine-start" : mayRestartEngine ? "engine-restart" : nil }
    @Published var step: SetupStep {
        didSet {
            preferences.set(step.id, forKey: "setupStep")
            updateLoginMonitoring()
            if launched && engineHeld(at: oldValue) && !engineHeld { startEngine() }
        }
    }
    @Published private(set) var setupCompleted: Bool
    /// Whether a browser has been sent to Radar, which may then keep settings at its address.
    @Published private(set) var radarOpened: Bool
    @Published private(set) var completingSetup = false
    @Published private(set) var setupOpenFailed = false
    @Published private(set) var loginState = LoginState.unknown
    var loginEnabled: Bool { loginState == .on }
    @Published private(set) var loginBusy = false
    @Published private(set) var loginError = false
    var changed: (() -> Void)?
    var panelOpen = false
    private var failures = 0
    private var pending = false
    private var forceScheduleRead = false
    private var forceNotesRead = false
    private var notesVisible = false
    private var notesFor: String?
    private var scheduleReadAt: Date?
    private var scheduleInstallation: Installation?
    private var openAfterRead: BrowserRoute?
    private var openFailed: (() -> Void)?
    /// A page a click asked for while the engine was still starting.
    private var openWhenRunning: BrowserRoute?
    /// A delivery is under way, which lasts as long as macOS's question does.
    private var deliveringAlerts = false
    private var task: Task<Void, Never>?
    private var controlTask: Task<Void, Never>?
    private var timer: Timer?
    private(set) var loginTimer: Timer?
    private(set) var setupVisible = false
    /// A version an automatic check found while something held its window back.
    var heldUpdateWindow: String?
    let registrationURL: URL
    private let installationSource: InstallationSource
    private let readStatus: @Sendable (Installation) async throws -> VerifiedStatus
    private let performScan: @Sendable (ScanAction, Installation, InstallationSource) async throws -> ScanOutcome
    private let readSchedule: @Sendable (VerifiedStatus, InstallationSource, String) async throws -> ScheduleState
    private let performPause: @Sendable (PauseAction, Installation, InstallationSource, String) async throws -> ScheduleState
    private let timezone: @Sendable () -> String
    private let engine: EngineClient
    private let readNotes: @Sendable (VerifiedStatus, InstallationSource) async throws -> InstalledNotes
    private let openBrowser: (URL) -> Bool
    private let decideMode: (() -> LaunchMode)?
    private let reopen: () -> Void
    private let preferences: UserDefaults
    private let loginService: LoginService
    let bundleURL: URL
    private let homeURL: URL
    var installed: Bool { AppLocation.isInstalled(bundleURL, home: homeURL) }
    var shouldShowSetupAtLaunch: Bool { ownsEngine && !setupCompleted && !preferences.bool(forKey: "setupDeferred") }
    /// An owned engine, and with it every scheduled scan, waits until setup has begun in a copy
    /// inside Applications: past Welcome, or finished. Opening the download or leaving Welcome
    /// unanswered starts nothing.
    var engineHeld: Bool { engineHeld(at: step) }
    var setupPending: Bool { ownsEngine && !setupCompleted }
    private func engineHeld(at step: SetupStep) -> Bool {
        ownsEngine && !setupCompleted && (step == .welcome || !installed)
    }
    private(set) var lastGood: VerifiedStatus?
    init(_ dependencies: LauncherDependencies) {
        mode = dependencies.mode
        if case .owned = dependencies.mode { ownedEngine = dependencies.ownedEngine }
        else { ownedEngine = nil }
        hostState = ownedEngine == nil ? nil : .stopped
        copy = LauncherCopy(language: dependencies.language)
        updates = dependencies.updates
            ?? UpdateDemo.updates(preferences: dependencies.preferences, copy: LauncherCopy(language: dependencies.language))
        notifications = LauncherNotifications(preferences: dependencies.preferences, service: dependencies.notificationService)
        registrationURL = dependencies.registration
        installationSource = dependencies.installation
        readStatus = dependencies.readStatus
        performScan = dependencies.performScan
        readSchedule = dependencies.readSchedule
        performPause = dependencies.performPause
        timezone = dependencies.timezone
        engine = dependencies.engine
        readNotes = dependencies.readNotes
        launcherVersion = dependencies.launcherVersion
        openBrowser = dependencies.openBrowser
        decideMode = dependencies.decideMode
        reopen = dependencies.reopen
        preferences = dependencies.preferences
        portFree = dependencies.portFree
        // The engine's own identity says where it serves; an isolated run passes a port of its own.
        let served = (try? dependencies.installation.current()).flatMap { URLComponents(string: $0.apiOrigin)?.port }
        if case .owned = dependencies.mode, let served { enginePort = served }
        else { enginePort = EnginePort.saved(in: dependencies.preferences) }
        loginService = dependencies.loginService
        bundleURL = dependencies.bundleURL
        homeURL = dependencies.homeURL
        setupCompleted = preferences.bool(forKey: "setupCompleted")
        radarOpened = preferences.bool(forKey: "radarOpened")
        setupLoginChoice = preferences.object(forKey: "setupLoginChoice") as? Bool ?? true
        let saved = preferences.string(forKey: "setupStep").flatMap(SetupStep.init(id:)) ?? .welcome
        step = saved == .installation && AppLocation.isInstalled(bundleURL, home: homeURL) ? .connection : saved
        if let notice = dependencies.updateNotice, preferences.string(forKey: "updateNoticeDismissed") != notice.id.uuidString {
            updateNotice = notice
            if notice.kind == .rolledBack { updates.suppress(notice.to) }
        }
        if ownsEngine, let operations = dependencies.installOperations {
            installer = UpdateInstaller(operations: operations)
        }
    }
    func dismissUpdateNotice() {
        guard let notice = updateNotice else { return }
        preferences.set(notice.id.uuidString, forKey: "updateNoticeDismissed")
        updateNotice = nil
    }
    func open(_ route: BrowserRoute) { refresh(open: route) }
    /// Opens the route after a fresh read, or calls `otherwise` when the engine does not answer or
    /// the browser does not open, so the person always sees something.
    func open(_ route: BrowserRoute, otherwise: @escaping () -> Void) {
        guard mayReadStatus else { otherwise(); return }
        openFailed = otherwise
        refresh(open: route)
    }
    /// Opens the page a clicked notification is about. A click can launch the app or find the engine
    /// starting: the panel shows that, and the page opens once the engine runs.
    func openClicked(_ route: BrowserRoute, otherwise: @escaping () -> Void) {
        if !mayReadStatus, permitsActivity, hostState != .needsAttention { openWhenRunning = route }
        open(route, otherwise: otherwise)
    }
    /// Opening the app again leads straight to the radar when the panel has nothing the person
    /// needs to see first: the engine answered, nothing asks for attention, and no update is
    /// running or reporting its result.
    var reopenOpensRadar: Bool {
        guard let verified, installer?.activity == nil, updateNotice == nil,
              verified.presentation.activity != .updating else { return false }
        switch hostState {
        case .needsAttention, .starting, .backingOff, .stopped: return false
        case .running, nil: return verified.presentation.hold?.kind != .attention
        }
    }
    var preview: Bool { Bundle.main.object(forInfoDictionaryKey: "RoleBandPreview") as? Bool ?? false }
    var titleKey: String {
        if let key = hostTitleKey { return key }
        if attached && engineState == .stopped { return "attached-stopped-title" }
        if let verified { return verified.presentation.titleKey }
        switch problem {
        case .invalidResponse: return "incorrect"
        case .none: return "connecting"
        default: return "disconnected"
        }
    }
    var helpKey: String? {
        if hostState == .needsAttention {
            switch hostProblem {
            case .databaseInUse: return "host-in-use-body"
            // With a free port on offer, the message names the button's own words.
            case .portInUse where portSuggestion != nil:
                return portConflict?.holder == nil ? "host-port-move-body" : "host-port-holder-move-body"
            case .portInUse: return portConflict?.holder == nil ? "host-port-body" : "host-port-holder-body"
            default: return "host-attention-body"
            }
        }
        if case .backingOff = hostState { return "host-recovering-body" }
        if attached && engineState == .stopped { return "attached-stopped-body" }
        if let verified { return verified.presentation.reasonKey(source: attached) }
        switch problem {
        case .missingInstallation: return "missing"
        case .upgradeRequired: return "upgrade"
        case .identityMismatch, .invalidInstallation: return "invalid"
        default: return nil
        }
    }
    /// Setup's reason when another program holds what the engine needs, so it never started: the
    /// panel's message, which names the program and says scanning starts once it lets go.
    var setupStopKey: String? {
        guard hostState == .needsAttention, hostProblem == .portInUse || hostProblem == .databaseInUse else { return nil }
        return helpKey
    }
    /// Why setup's last port move was refused, while the port still keeps setup stopped: the offered
    /// port may have been taken since it was offered.
    var setupPortRefusal: PortRefusal? { setupStopKey != nil && hostProblem == .portInUse ? portRefusal : nil }
    /// The note on what a port move changes in the browser. Until a browser has been sent to Radar
    /// it keeps nothing at the engine's address, so nothing would change. Setup completes by opening
    /// Radar, or after the person skipped that, so a completed setup counts too.
    var showsPortNote: Bool { setupCompleted || radarOpened }
    private func noteRadarOpened() {
        guard !radarOpened else { return }
        radarOpened = true
        preferences.set(true, forKey: "radarOpened")
    }
    /// The database row while setup runs: one the engine never began is waiting, not being created.
    var setupDatabaseState: String { preparation?.database ?? (preparationFailed ? "waiting" : "creating") }
    /// The named values `helpKey`'s message takes.
    var helpValues: [String: String] {
        guard hostState == .needsAttention, hostProblem == .portInUse else { return [:] }
        var values = ["port": String(portConflict?.port ?? enginePort)]
        if let holder = portConflict?.holder { values["program"] = holder }
        if let portSuggestion { values["free"] = String(portSuggestion) }
        return values
    }
    private var hostTitleKey: String? {
        switch hostState {
        case .starting: preparation == nil ? "host-starting" : "first-preparing-title"
        case .backingOff: "host-recovering"
        case .needsAttention: hostProblem == .portInUse ? "host-port-title" : "host-attention"
        case .stopped: "host-stopped"
        default: nil
        }
    }
    var symbol: String {
        switch hostState {
        case .needsAttention: "exclamationmark.triangle"
        case .starting, .backingOff: "arrow.triangle.2.circlepath"
        default: verified?.presentation.symbol ?? "network.slash"
        }
    }
    /// What the light shows, in the menu bar and in the panel. Every state has its own mark, so none
    /// is told by a badge alone. New roles change nothing: they arrive most days, and a mark lit most
    /// days says nothing.
    var light: LightState {
        if installer?.activity == .restarting { return .looking }
        switch hostState {
        case .needsAttention, .stopped: return .needsYou
        case .starting, .backingOff: return .looking
        case .running, nil: break
        }
        // Before the first answer the engine is on its way; after a failed read it is not there.
        guard let status = verified?.presentation else { return problem == nil ? .looking : .needsYou }
        if status.hold?.kind == .attention { return .needsYou }
        if status.isActive { return .looking }
        return status.hold != nil || status.queued != nil ? .asleep : .calm
    }
    /// Whether the light on Get ready is glad to come to rest: every part is there, not only the ones
    /// Continue needs while the model waits for a connection.
    var preparationGreets: Bool { preparation?.modelComplete == true }
    /// The light on setup's Get ready page: asleep until the first part is done, at rest once every
    /// part it waits for is.
    var preparationLight: LightState {
        if preparationFailed { return .needsYou }
        guard let preparation else { return preparationReady ? .calm : .asleep }
        // Without a connection the model waits, and the person can go on.
        if preparationReady && (preparation.modelComplete || preparation.reason == "offline") { return .calm }
        return preparation.database == "ready" || preparation.service == "ready" || preparation.modelComplete ? .looking : .asleep
    }
    /// The menu-bar icon's spoken label: the state, then an offered update's version.
    var menuBarTitle: String {
        let state = "RoleBand: \(text(titleKey, helpValues))"
        guard updateOffered, let version = updates.offered?.version else { return state }
        return state + ". " + text("update-ready", ["version": version])
    }
    func text(_ key: String) -> String { copy.text(key) }
    func text(_ key: String, _ values: [String: String]) -> String { copy.text(key, values) }

    func refresh(open route: BrowserRoute? = nil, includeSchedule: Bool = false, includeNotes: Bool = false) {
        // A reopen queued behind a scan or pause request whose engine then stopped shows the
        // panel now, rather than the radar whenever the engine comes back.
        guard mayReadStatus else {
            if let fallback = openFailed {
                openAfterRead = nil
                openFailed = nil
                fallback()
            }
            return
        }
        timer?.invalidate()
        if let route { openAfterRead = route }
        forceScheduleRead = forceScheduleRead || includeSchedule
        forceNotesRead = forceNotesRead || includeNotes
        if checking || controlBusy { pending = true; return }
        let loadSchedule = forceScheduleRead
        let loadNotes = forceNotesRead
        forceScheduleRead = false
        forceNotesRead = false
        checking = true
        changed?()
        task = Task {
            var candidate: Installation?
            do {
                let installation = try installationSource.current()
                candidate = installation
                let result = try await readStatus(installation)
                try Task.checkCancellation()
                // A replacement registration invalidates an in-flight reply.
                try installationSource.confirm(installation)
                if scheduleInstallation != installation {
                    scheduleState = nil
                    scheduleReadAt = nil
                    scheduleFailed = false
                }
                // The status says how scans start; only an engine that does not is asked for its
                // roster-bearing schedule, at most once a minute while visible, apart from explicit refreshes.
                if let schedule = result.scan?.schedule {
                    scheduleState = schedule
                    scheduleFailed = false
                    scheduleInstallation = installation
                } else if loadSchedule || (panelOpen && (scheduleReadAt.map { Date().timeIntervalSince($0) >= 60 } ?? true)) {
                    do {
                        scheduleState = try await readSchedule(result, installationSource, timezone())
                        scheduleFailed = false
                    } catch is CancellationError { throw CancellationError() }
                    catch { scheduleState = nil; scheduleFailed = true }
                    scheduleReadAt = Date()
                    scheduleInstallation = installation
                    try installationSource.confirm(installation)
                }
                verified = result
                if ownsEngine, setupCompleted, result.topPicksOn { notifications.picksAreOn() }
                // The engine answering is the response a start request waits for.
                if controlMessage == "engine-requested" { controlMessage = nil }
                observeVersion(result)
                if notesVisible && (loadNotes || (installedNotes == nil && !notesFailed)) {
                    do {
                        installedNotes = try await readNotes(result, installationSource)
                        notesFailed = false
                    } catch is CancellationError { throw CancellationError() }
                    catch { installedNotes = nil; notesFailed = true }
                    try installationSource.confirm(installation)
                }
                engineState = nil
                if !ownsEngine { engineLogDirectory = nil }
                lastGood = result
                problem = nil
                failures = 0
                // A browser that does not open says nothing about the engine, which just answered.
                if let route = openAfterRead {
                    // A reopen decided on the last status; this fresh one may have something to say.
                    if route == .radar && openFailed != nil && !reopenOpensRadar { openFailed?() }
                    else if openBrowser(try route.url(for: installation)) { noteRadarOpened() }
                    else { controlMessage = "setup-browser-error"; openFailed?() }
                }
            } catch is CancellationError {
                // A host change or `stop()` cancels a read; the next `refresh()` must find the model
                // idle. `stop()` clears the fallback first, so only a host change shows the panel.
                openAfterRead = nil
                openFailed?()
                openFailed = nil
                pending = false
                checking = false
                changed?()
                return
            }
            catch {
                verified = nil
                installedNotes = nil
                notesFor = nil
                notesFailed = notesVisible
                hasNewRelease = false
                scheduleState = nil
                scheduleInstallation = nil
                scheduleReadAt = nil
                problem = error as? ConnectionProblem ?? .unavailable
                engineState = nil
                engineLogDirectory = HomeLayout(homeURL).data.appendingPathComponent("logs")
                if attached, problem == .unavailable, let candidate {
                    engineState = await engine.inspect(candidate, registration: registrationURL, home: homeURL)
                    engineLogDirectory = engine.logDirectory(candidate, registration: registrationURL, home: homeURL) ?? engineLogDirectory
                }
                failures = min(6, failures + 1)
                if openAfterRead != nil { openFailed?() }
            }
            openAfterRead = nil
            openFailed = nil
            checking = false
            changed?()
            if pending {
                pending = false
                refresh()
            } else {
                schedule()
            }
        }
    }
    private func schedule() {
        let active = verified.map { $0.presentation.isActive } ?? false
        let delay = PollPolicy.delay(panelOpen: panelOpen, active: active, failures: failures)
        let next = Timer(timeInterval: delay, repeats: false) { [weak self] _ in
            Task { @MainActor in self?.refresh() }
        }
        next.tolerance = min(5, delay / 10)
        RunLoop.main.add(next, forMode: .common)
        timer = next
    }
    func stop() {
        openFailed = nil
        task?.cancel(); controlTask?.cancel(); timer?.invalidate(); loginTimer?.invalidate(); loginTimer = nil
        hostMonitor?.cancel(); hostMonitor = nil
    }

    func launch() {
        guard permitsActivity, !launched else { return }
        launched = true
        refreshLogin()
        if ownsEngine {
            engineLogDirectory = HomeLayout(homeURL).data.appendingPathComponent("logs")
            monitorHost()
            if !engineHeld { startEngine() }
        } else { refresh() }
    }

    private func monitorHost() {
        guard ownedEngine != nil, hostMonitor == nil else { return }
        hostMonitor = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refreshHost()
                do { try await Task.sleep(for: .seconds(1)) } catch { return }
            }
        }
    }

    /// Shows what the engine left since the last look. Until setup is done the person has not met
    /// the switch, so alerts from before then are dropped; the dashboard keeps its own list.
    func takeAlerts() {
        guard ownsEngine, !shuttingDown else { return }
        let folder = EngineAlerts.folder(HomeLayout(homeURL).data)
        guard setupCompleted, notifications.isOn else { _ = EngineAlerts.take(folder); return }
        guard !deliveringAlerts, EngineAlerts.waiting(folder) else { return }
        deliveringAlerts = true
        Task {
            await notifications.deliver { shuttingDown ? [] : EngineAlerts.take(folder) }
            deliveringAlerts = false
        }
    }

    func refreshHost() async {
        guard let ownedEngine, !shuttingDown else { return }
        takeAlerts()
        let snapshot = await ownedEngine.snapshot()
        guard !shuttingDown, !Task.isCancelled else { return }
        let previous = hostState
        // This runs every second; a published value is set only when it changes, so an idle
        // engine redraws nothing.
        if hostState != snapshot.state { hostState = snapshot.state }
        if preparation != snapshot.preparation { preparation = snapshot.preparation }
        if diagnosticLines != snapshot.diagnostics { diagnosticLines = snapshot.diagnostics }
        if hostProblem != snapshot.problem { hostProblem = snapshot.problem }
        if portConflict != snapshot.portConflict { portConflict = snapshot.portConflict }
        let suggestion = freeSuggestion()
        if portSuggestion != suggestion { portSuggestion = suggestion }
        if snapshot.state != .running {
            task?.cancel()
            timer?.invalidate()
            if verified != nil { verified = nil }
            if scheduleState != nil { scheduleState = nil }
            scheduleInstallation = nil
            scheduleReadAt = nil
            if scheduleFailed { scheduleFailed = false }
            if installedNotes != nil { installedNotes = nil }
            notesFor = nil
            if hasNewRelease { hasNewRelease = false }
            if problem != .unavailable { problem = .unavailable }
        }
        if previous != hostState {
            failures = 0
            changed?()
            let held = openWhenRunning
            if hostState == .running || hostState == .needsAttention { openWhenRunning = nil }
            if mayReadStatus, held != nil || !controlBusy { refresh(open: held) }
        }
    }

    func shutdown() async -> Bool {
        if let shutdownTask { return await shutdownTask.value }
        let next = Task { await stopForQuit() }
        shutdownTask = next
        let stopped = await next.value
        if !stopped { shutdownTask = nil }
        return stopped
    }

    private func stopForQuit() async -> Bool {
        shuttingDown = true
        stop()
        updates.stop()
        guard ownsEngine, let ownedEngine else { return true }
        do {
            try await ownedEngine.stop()
            hostState = .stopped
            return true
        } catch {
            let snapshot = await ownedEngine.snapshot()
            hostState = .needsAttention
            diagnosticLines = snapshot.diagnostics
            controlMessage = "host-stop-failed"
            shuttingDown = false
            controlBusy = false
            monitorHost()
            updates.start()
            installer?.quitRefused()
            changed?()
            return false
        }
    }

    func launchAndWait() async { launch(); await controlTask?.value; await task?.value }
    /// Showing the panel or the status window and returning to the app read the roster-bearing
    /// schedule only through the once-a-minute throttle; a read already in flight answers for the
    /// activation that showing the panel causes.
    func panelShown() {
        panelOpen = true
        Task { await notifications.refresh() }
        refresh()
    }
    /// Try again makes the startup decision again before it reads the status: when the source
    /// install is gone, or the database is now the app's to run, only a fresh copy of the app starts
    /// as that decision says. An owned engine decides again in its own Restart.
    func retry() {
        if attached, let decided = decideMode?(), decided != .attach { reopen(); return }
        refresh(includeSchedule: true)
    }
    func becameActive() {
        Task { await notifications.refresh() }
        if !checking { refresh() }
    }
    func refreshAndWait(includeSchedule: Bool = false, includeNotes: Bool = false) async {
        refresh(includeSchedule: includeSchedule, includeNotes: includeNotes); await task?.value
    }
    private func observeVersion(_ status: VerifiedStatus) {
        let key = status.installation.instance + "@" + status.installation.apiOrigin + "#" + status.engineVersion
        if notesFor != key {
            installedNotes = nil
            notesFailed = false
            notesFor = key
        }
        guard let version = ReleaseVersion(status.engineVersion) else { hasNewRelease = false; return }
        var seen = preferences.dictionary(forKey: "seenInstalledReleases") as? [String: String] ?? [:]
        if let previous = seen[status.installation.instance].flatMap(ReleaseVersion.init) {
            hasNewRelease = previous < version
        } else {
            seen[status.installation.instance] = status.engineVersion
            preferences.set(seen, forKey: "seenInstalledReleases")
            hasNewRelease = false
        }
    }
    func setNotesVisible(_ visible: Bool) {
        notesVisible = visible
        if visible { notesFailed = false }
    }
    func acknowledgeNotes() {
        guard notesVisible, let notes = installedNotes, let status = verified,
              notes.version == status.engineVersion, notes.identity.instance == status.installation.instance,
              notes.identity.apiOrigin == status.installation.apiOrigin,
              (try? installationSource.current()) == status.installation else { return }
        var seen = preferences.dictionary(forKey: "seenInstalledReleases") as? [String: String] ?? [:]
        if let version = ReleaseVersion(notes.version),
           seen[notes.identity.instance].flatMap(ReleaseVersion.init).map({ $0 < version }) ?? true {
            seen[notes.identity.instance] = notes.version
            preferences.set(seen, forKey: "seenInstalledReleases")
        }
        hasNewRelease = false
    }
    func scan(_ action: ScanAction) {
        guard permitsActivity, !controlBusy, let status = verified, status.scanAction == action else { return }
        requestedScan = action
        control(prefix: "scan", refreshSchedule: false) {
            try await self.performScan(action, status.installation, self.installationSource).key
        }
    }
    /// Puts a scan request in flight for renders only.
    func showRequest(_ action: ScanAction) { requestedScan = action }
    func pause(_ action: PauseAction) {
        guard permitsActivity, !controlBusy, let status = verified, let plan = scheduleState,
              (action == .resume) == plan.isPaused(), action == .resume || plan.pausable else { return }
        control(prefix: "pause", refreshSchedule: true) {
            _ = try await self.performPause(action, status.installation, self.installationSource, self.timezone())
            return action == .resume ? "pause-resumed" : "pause-confirmed"
        }
    }
    func startEngine() {
        guard !controlBusy, let ownedEngine, mayStartEngine || mayRestartEngine else { return }
        let restarting = mayRestartEngine
        task?.cancel()
        timer?.invalidate()
        control(prefix: "engine", refreshSchedule: false) {
            do {
                if restarting { try await ownedEngine.restart() }
                else { try await ownedEngine.start() }
            } catch {
                await self.refreshHost()
                throw error
            }
            await self.refreshHost()
            self.failures = 0
            return "engine-requested"
        }
    }
    /// Moves the app's engine to `port` and starts it there. The choice is saved only once the
    /// engine has moved, so a refused port leaves the saved one in force.
    func usePort(_ port: Int) {
        guard ownsEngine, let ownedEngine, !controlBusy, !shuttingDown else { return }
        portRefusal = nil
        guard EnginePort.allowed.contains(port) else { portRefusal = .invalid; return }
        guard EnginePort.usable(port) else { portRefusal = .blocked(port); return }
        if port == enginePort {
            // The port the engine already has: only a held port needs anything, and that is a restart.
            if hostProblem == .portInUse { startEngine() }
            return
        }
        guard portFree(port) else {
            portRefusal = .busy(port)
            portSuggestion = freeSuggestion()
            return
        }
        task?.cancel()
        timer?.invalidate()
        control(prefix: "engine", refreshSchedule: false) {
            var held = true
            do {
                // A quit cancels this task but not the engine's own work: each step checks, so the
                // engine never starts again after the quit stopped it.
                let previous = self.enginePort
                try await ownedEngine.stop()
                try Task.checkCancellation()
                _ = try await ownedEngine.use(port)
                self.enginePort = port
                self.lastGood = nil
                try Task.checkCancellation()
                // Setup can release its hold while the engine stops, so the hold is read now.
                held = self.engineHeld
                if !held {
                    do { try await ownedEngine.start() } catch HostProblem.portInUse {
                        // Another program took the port while the engine stopped. The engine goes
                        // back to its port and the saved choice stays as it was.
                        _ = try await ownedEngine.use(previous)
                        self.enginePort = previous
                        self.portRefusal = .busy(port)
                        try Task.checkCancellation()
                        try? await ownedEngine.start()
                        await self.refreshHost()
                        return nil
                    } catch {
                        // The engine is on the new port and something other than the port stopped
                        // it, so the choice is kept: the next launch and the update helper use it too.
                        EnginePort.save(port, in: self.preferences)
                        throw error
                    }
                }
                // Saved once the engine has started on the port, which was free when it started, or,
                // while setup holds it, once it moved. The engine listens a moment later: a program
                // that takes the port first shows as the port in use, with a way to move again.
                EnginePort.save(port, in: self.preferences)
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                if self.enginePort != port { self.portRefusal = .failed(port) }
                await self.refreshHost()
                throw error
            }
            await self.refreshHost()
            self.failures = 0
            return held ? nil : "engine-requested"
        }
    }
    func usePortAndWait(_ port: Int) async { usePort(port); await controlTask?.value; await task?.value }
    func clearPortRefusal() { portRefusal = nil }

    /// The engine's suggestion while it is still free, else the next free port after it.
    private func freeSuggestion() -> Int? {
        guard hostProblem == .portInUse, let offered = portConflict?.suggestion else { return nil }
        return portFree(offered) ? offered : EnginePort.suggestion(after: offered, isFree: portFree)
    }

    private func control(prefix: String, refreshSchedule: Bool, operation: @escaping @MainActor () async throws -> String?) {
        timer?.invalidate()
        controlBusy = true
        controlMessage = nil
        controlTask = Task {
            do {
                let message = try await operation()
                try Task.checkCancellation()
                controlMessage = message
            } catch is CancellationError {
                controlBusy = false
                requestedScan = nil
                return
            } catch let held as HostProblem where held == .portInUse || held == .databaseInUse {
                // The status already names what holds the port or the data; a second line adds nothing.
                controlMessage = nil
            } catch ControlProblem.stateChanged { controlMessage = prefix + "-state-changed" }
            catch ControlProblem.refused { controlMessage = prefix + "-refused" }
            catch { controlMessage = prefix + "-unconfirmed" }
            controlBusy = false
            requestedScan = nil
            guard !Task.isCancelled else { return }
            pending = false
            refresh(includeSchedule: refreshSchedule)
        }
    }
    func scanAndWait(_ action: ScanAction) async { scan(action); await controlTask?.value; await task?.value }
    func pauseAndWait(_ action: PauseAction) async { pause(action); await controlTask?.value; await task?.value }
    func startEngineAndWait() async { startEngine(); await controlTask?.value; await task?.value }
    func refreshLogin() {
        guard permitsActivity else { return }
        loginState = loginService.state()
    }
    func setSetupVisible(_ visible: Bool) {
        setupVisible = visible
        updateLoginMonitoring()
    }
    private func updateLoginMonitoring() {
        loginTimer?.invalidate()
        loginTimer = nil
        guard setupVisible, step == .login else { return }
        refreshLogin()
        let next = Timer(timeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.setupVisible, self.step == .login else { return }
                self.refreshLogin()
            }
        }
        next.tolerance = 0.2
        RunLoop.main.add(next, forMode: .common)
        loginTimer = next
    }
    func setLogin(_ enabled: Bool, openApprovalSettings: Bool = true) async {
        guard permitsActivity, !loginBusy, !enabled || installed else { return }
        loginError = false
        refreshLogin()
        // Unregistering an app that never registered is not a request macOS has to answer.
        if !enabled, loginState == .off { return }
        loginBusy = true
        defer { loginBusy = false }
        do {
            try await loginService.setEnabled(enabled)
            refreshLogin()
            if enabled && loginState == .approval && openApprovalSettings { openLoginSettings() }
        } catch {
            refreshLogin()
            loginError = true
        }
    }
    func openLoginSettings() {
        refreshLogin()
        loginService.openSettings()
    }
    func prepareSetup() {
        guard ownsEngine, permitsActivity else { return }
        setupOpenFailed = false
        if setupCompleted { step = .welcome }
        if step == .installation && installed { step = .connection }
        preferences.set(false, forKey: "setupDeferred")
        refreshLogin()
        if setupCompleted { setupLoginChoice = loginState == .on || loginState == .approval }
        refresh()
    }
    func deferSetup() { preferences.set(true, forKey: "setupDeferred") }
    func advance() { step = step.next(connected: preparationReady, installed: installed) }
    func chooseSetupLogin(_ enabled: Bool) async {
        guard ownsEngine, permitsActivity else { return }
        setupLoginChoice = enabled
        preferences.set(enabled, forKey: "setupLoginChoice")
        await setLogin(enabled, openApprovalSettings: false)
    }
    func advanceSetup() async {
        guard ownsEngine, permitsActivity, !loginBusy else { return }
        if step == .login {
            let registered = loginState == .on || loginState == .approval
            if registered != setupLoginChoice { await setLogin(setupLoginChoice, openApprovalSettings: false) }
            guard !loginError else { return }
            // macOS's question stays up until it is answered, so setup goes on beside it.
            if notifications.isOn { Task { await notifications.ask() } }
        }
        advance()
    }
    func goBack() { step = step.previous(installed: installed) }
    func dismissSetup() {
        if step != .done || !finish() { deferSetup() }
    }
    func completeAndOpen() async -> Bool {
        guard !completingSetup, !checking, !controlBusy, step == .done else { return false }
        guard installed else { step = .installation; return false }
        completingSetup = true
        setupOpenFailed = false
        defer { completingSetup = false }
        await refreshAndWait()
        guard let status = verified else { step = .connection; return false }
        do {
            try installationSource.confirm(status.installation)
            let url = try BrowserRoute.radar.url(for: status.installation)
            guard finish() else { return false }
            setupOpenFailed = !openBrowser(url)
            if !setupOpenFailed { noteRadarOpened() }
            return !setupOpenFailed
        } catch {
            verified = nil
            problem = error as? ConnectionProblem ?? .unavailable
            step = .connection
            return false
        }
    }
    @discardableResult func finish() -> Bool {
        guard installed, verified != nil else {
            step = installed ? .connection : .installation
            return false
        }
        setupCompleted = true
        preferences.set(true, forKey: "setupCompleted")
        return true
    }
}
