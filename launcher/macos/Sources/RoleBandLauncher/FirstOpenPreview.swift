import Foundation
import LauncherCore

@MainActor
enum FirstOpenPreview {
    static func model(preferences: UserDefaults, language: String?, arguments: [String]) async throws -> LauncherModel {
        let phase = arguments.first(where: { $0.hasPrefix("--prepare-state=") }).map { String($0.dropFirst(16)) } ?? "downloading"
        // A copy past Welcome, whose engine starts at launch: one still on Welcome holds its engine,
        // so there would be no preparation to show.
        if let step = arguments.dropFirst(3).first.flatMap(Int.init).flatMap(SetupStep.init(rawValue:)) {
            preferences.set(step.id, forKey: "setupStep")
        }
        let login = arguments.first(where: { $0.hasPrefix("--login-state=") }).map { String($0.dropFirst(14)) } ?? "off"
        let home = FileManager.default.temporaryDirectory.appendingPathComponent("setup-render-\(UUID().uuidString)")
        let identity = try JSONDecoder().decode(Installation.self, from: Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58329","version":"0.1.0","format":1}"#.utf8))
        let reason: Any
        if phase == "offline" { reason = "offline" }
        else if phase == "failed" { reason = "database_failed" }
        else { reason = NSNull() }
        let progress: [String: Any] = [
            "format": 1, "database": phase == "starting" ? "creating" : phase == "failed" ? "failed" : "ready",
            "service": phase == "starting" || phase == "failed" ? "starting" : "ready",
            "model": phase == "done" ? "ready" : phase == "downloading" ? "downloading" : "waiting",
            "downloaded_bytes": phase == "done" ? 600153516 : phase == "starting" || phase == "failed" ? 0 : 234059871,
            "total_bytes": 600153516, "tier": "fp32", "reason": reason,
        ]
        let preparation = try JSONDecoder().decode(EnginePreparation.self, from: JSONSerialization.data(withJSONObject: progress))
        let snapshot = OwnedEngineSnapshot(state: preparation.failed ? .needsAttention : preparation.ready ? .running : .starting,
                                          preparation: preparation)
        let host = OwnedEngineService(start: {}, restart: {}, stop: {}, snapshot: { snapshot })
        let service = LoginService(state: {
            switch login { case "on": .on; case "approval": .approval; default: .off }
        }, setEnabled: { _ in }, openSettings: {})
        // `--notifications=waiting`: macOS's question is still unanswered.
        let waiting = arguments.contains("--notifications=waiting")
        var dependencies = LauncherDependencies(mode: .owned(leftover: nil), ownedEngine: host,
            registration: HomeLayout(home).registration, installation: .fixed(identity), readStatus: { installation in
                var response = try JSONSerialization.jsonObject(with: JSONEncoder().encode(installation)) as! [String: Any]
                response["status"] = ["observed_at": "2026-10-30T12:00:00Z", "activity": "idle", "attention": [], "model": "preparing"]
                return try StatusClient.decode(JSONSerialization.data(withJSONObject: ["db": "ok", "launcher": response]),
                                               status: 200, installation: installation)
            }, openBrowser: { _ in false }, preferences: preferences, loginService: service,
            bundleURL: home.appendingPathComponent("Applications/RoleBand.app"), homeURL: home, language: language)
        if waiting { dependencies.notificationService = .unanswered }
        let model = LauncherModel(dependencies)
        if waiting { await model.notifications.showWaiting() }
        return model
    }
}

extension NotificationService {
    /// A Mac whose question nobody answers, for previews.
    static var unanswered: Self {
        Self(permission: { .undecided }, request: { try? await Task.sleep(for: .seconds(3600)); return false },
             post: { _ in }, openSettings: {})
    }
}
extension LauncherNotifications {
    /// Asks and returns once the question is up.
    func showWaiting() async {
        Task { await ask() }
        while !waiting { await Task.yield() }
    }
}
