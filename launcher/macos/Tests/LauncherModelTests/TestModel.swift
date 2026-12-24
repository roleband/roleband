import Foundation
import LauncherCore
@testable import RoleBandLauncher

extension LauncherModel {
    /// A model that reaches nothing on this Mac unless a test passes it: its registration, home,
    /// preferences and app location are fresh temporary ones, the browser and login item are stand-ins,
    /// and its update feed is offline.
    convenience init(registration: URL? = nil, installation: InstallationSource? = nil,
                     mode: LaunchMode = .owned(leftover: nil), ownedEngine: OwnedEngineService? = nil,
                     readStatus: @escaping @Sendable (Installation) async throws -> VerifiedStatus = StatusClient.read,
                     performScan: @escaping @Sendable (ScanAction, Installation, InstallationSource) async throws -> ScanOutcome = ScanClient.perform,
                     readSchedule: @escaping @Sendable (VerifiedStatus, InstallationSource, String) async throws -> ScheduleState = ScheduleClient.read,
                     performPause: @escaping @Sendable (PauseAction, Installation, InstallationSource, String) async throws -> ScheduleState = ScheduleClient.perform,
                     timezone: @escaping @Sendable () -> String = { TimeZone.current.identifier },
                     engine: EngineClient = EngineClient(),
                     readNotes: @escaping @Sendable (VerifiedStatus, InstallationSource) async throws -> InstalledNotes = ReleaseClient.read,
                     launcherVersion: String? = nil,
                     openBrowser: @escaping (URL) -> Bool = { _ in true },
                     preferences: UserDefaults? = nil,
                     loginService: LoginService = LoginService(state: { .off }, setEnabled: { _ in }, openSettings: {}),
                     notificationService: NotificationService = .none,
                     bundleURL: URL? = nil, homeURL: URL? = nil, language: String? = nil,
                     updates: LauncherUpdates? = nil, installOperations: UpdateInstallerOperations? = nil,
                     updateNotice: UpdateNotice? = nil, portFree: @escaping @Sendable (Int) -> Bool = EnginePort.isUnused,
                     decideMode: (() -> LaunchMode)? = nil, reopen: @escaping () -> Void = {}) {
        let scratch = FileManager.default.temporaryDirectory.appendingPathComponent("launcher-model-\(UUID().uuidString)")
        let home = homeURL ?? scratch.appendingPathComponent("home")
        let registration = registration ?? HomeLayout(home).registration
        let preferences = preferences ?? .scratch("launcher-model")
        var dependencies = LauncherDependencies(
            mode: mode, ownedEngine: ownedEngine,
            registration: registration, installation: installation ?? .registration(registration), readStatus: readStatus,
            performScan: performScan, readSchedule: readSchedule, performPause: performPause, timezone: timezone,
            engine: engine, readNotes: readNotes, launcherVersion: launcherVersion, openBrowser: openBrowser,
            preferences: preferences,
            loginService: loginService, notificationService: notificationService, bundleURL: bundleURL ?? scratch.appendingPathComponent("RoleBand.app"),
            homeURL: home, language: language, updates: updates ?? .offline(preferences), installOperations: installOperations,
            updateNotice: updateNotice, portFree: portFree)
        dependencies.decideMode = decideMode
        dependencies.reopen = reopen
        self.init(dependencies)
    }
}

extension LauncherUpdates {
    /// Checks that never leave this Mac: a fresh install checks daily, so a model a test builds
    /// without its own updates would otherwise ask the production feed.
    static func offline(_ preferences: UserDefaults) -> LauncherUpdates {
        LauncherUpdates(preferences: preferences, fetch: { throw URLError(.notConnectedToInternet) }, authenticate: { _ in nil })
    }
}
