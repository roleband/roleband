import AppKit
import LauncherCore
import UserNotifications

/// What macOS says about this app's notifications.
enum NotificationPermission: Equatable, Sendable {
    case undecided, allowed, refused
}

/// macOS's notifications, as the app uses them. Tests and previews build their own.
@MainActor
struct NotificationService {
    var permission: () async -> NotificationPermission
    /// Asks macOS, which shows its question once and answers when the person does.
    var request: () async -> Bool
    var post: (EngineAlert) async -> Void
    var openSettings: () -> Void

    static var none: Self { Self(permission: { .allowed }, request: { true }, post: { _ in }, openSettings: {}) }
    static var system: Self {
        Self(permission: NativeNotifications.permission, request: NativeNotifications.request,
             post: NativeNotifications.post, openSettings: { NSWorkspace.shared.open(settings) })
    }
    /// This app's own page in Notifications; without `id` the pane opens on its list of apps.
    private static var settings: URL {
        URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id="
            + (Bundle.main.bundleIdentifier ?? LaunchMode.bundleIdentifier))!
    }
}

/// The engine's alerts as macOS notifications: the person's switch, macOS's permission, and the
/// alerts waiting for its answer. The switch starts on. macOS is asked when the person continues
/// past the switch in setup or turns it on; for a person whose setup ended without the question,
/// once Top picks is on or the first alert arrives.
@MainActor
final class LauncherNotifications: ObservableObject {
    static let preference = "notifications"
    @Published private(set) var isOn: Bool
    /// macOS refuses this app's notifications, so the switch alone shows nothing.
    @Published private(set) var refused = false
    /// macOS's question is unanswered. It is easy to miss: it leaves the screen on its own and
    /// waits in Notification Center, and until the answer no notification appears.
    @Published private(set) var waiting = false
    private let preferences: UserDefaults
    private let service: NotificationService
    private let now: () -> Date
    private var asking: Task<Bool, Never>?
    private var askedForPicks = false

    init(preferences: UserDefaults, service: NotificationService, now: @escaping () -> Date = Date.init) {
        self.preferences = preferences
        self.service = service
        self.now = now
        isOn = preferences.object(forKey: Self.preference) as? Bool ?? true
    }

    /// Saves the choice alone. Setup's switch does this; its Continue asks macOS.
    func choose(_ enabled: Bool) {
        isOn = enabled
        preferences.set(enabled, forKey: Self.preference)
    }
    /// The Settings switch: turning it on is the person asking for notifications, so macOS is asked now.
    func set(_ enabled: Bool) {
        choose(enabled)
        if enabled { Task { await ask() } }
    }
    func openSettings() { service.openSettings() }

    /// Whether macOS shows this app's notifications, asking it once if it was never asked. The
    /// question stays on screen until the person answers, so callers never wait for it on a click.
    @discardableResult func ask() async -> Bool {
        guard isOn else { return false }
        if let asking { return await asking.value }
        let task = Task { [service] in
            switch await service.permission() {
            case .allowed: return true
            case .refused: return false
            case .undecided:
                // The person may have turned the switch off while the permission was read.
                guard isOn else { return false }
                waiting = true
                defer { waiting = false }
                return await service.request()
            }
        }
        asking = task
        let allowed = await task.value
        asking = nil
        await refresh()
        return allowed
    }
    /// Reads what System Settings says now, for the switch's caption.
    func refresh() async {
        let permission = await service.permission()
        let refuses = permission == .refused
        if refused != refuses { refused = refuses }
        // System Settings can answer in place of the question.
        if waiting, permission != .undecided { waiting = false }
    }
    /// Top picks is on, whose news arrives here. Every status read says so; macOS is asked once.
    func picksAreOn() {
        guard isOn, !askedForPicks else { return }
        askedForPicks = true
        Task { await ask() }
    }
    /// Takes the alerts once macOS has answered and shows them, in order. Until then they stay
    /// where they are, so an app that quits while its question is up leaves them for the next one.
    /// What cannot be shown is taken all the same: a later permission brings no old news back.
    func deliver(_ take: () -> [EngineAlert]) async {
        let allowed = await ask()
        for alert in take() {
            guard allowed, isOn, !alert.isStale(at: now()) else { continue }
            await service.post(alert)
        }
    }
}

/// The notification center's side: posting, permission, and the click that comes back.
@MainActor
final class NativeNotifications: NSObject, UNUserNotificationCenterDelegate {
    private nonisolated static let opensKey = "opens"
    private let open: (String?) -> Void
    /// `open` takes the dashboard path of the notification the person clicked, or nil for the app.
    /// Create it before the app finishes launching, or a click that launched the app is lost.
    init(open: @escaping (String?) -> Void) {
        self.open = open
        super.init()
        UNUserNotificationCenter.current().delegate = self
    }
    // The notification center, its settings and its requests are not Sendable in every SDK.
    // These helpers use them only off the main actor, and only plain values cross.
    nonisolated static func permission() async -> NotificationPermission {
        switch await UNUserNotificationCenter.current().notificationSettings().authorizationStatus {
        case .notDetermined: .undecided
        case .denied: .refused
        default: .allowed
        }
    }
    nonisolated static func request() async -> Bool {
        (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert])) ?? false
    }
    nonisolated static func post(_ alert: EngineAlert) async {
        try? await UNUserNotificationCenter.current().add(request(for: alert))
    }
    /// The same words are the same news: a condition that comes back replaces its earlier
    /// notification and alerts again, so Notification Center holds one of each.
    nonisolated static func request(for alert: EngineAlert) -> UNNotificationRequest {
        let content = UNMutableNotificationContent()
        content.title = alert.title
        if let subtitle = alert.subtitle { content.subtitle = subtitle }
        content.body = alert.message
        if let opens = alert.opens { content.userInfo = [opensKey: opens] }
        let words = [alert.title, alert.subtitle ?? "", alert.message, alert.opens ?? ""].joined(separator: "\n")
        return UNNotificationRequest(identifier: words, content: content, trigger: nil)
    }
    nonisolated static func opens(_ content: UNNotificationContent) -> String? {
        (content.userInfo[opensKey] as? String).flatMap { BrowserRoute.isPage($0) ? $0 : nil }
    }
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                           withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list])
    }
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                           withCompletionHandler completionHandler: @escaping () -> Void) {
        let path = Self.opens(response.notification.request.content)
        let selected = response.actionIdentifier == UNNotificationDefaultActionIdentifier
        completionHandler()
        if selected { Task { @MainActor [weak self] in self?.open(path) } }
    }
}

/// Tells a click on a notification from opening the app again. macOS can report one click as both,
/// in either order; the click alone says what to open, so a reopen waits a moment for one. A click
/// accounts for one reopen: another is the person opening the app.
@MainActor
final class ReopenGate {
    private let wait: Duration
    private let quiet: Duration
    private var pending: Task<Void, Never>?
    /// Until when a reopen may be the report of a click whose reopen has not come yet.
    private var owedUntil: ContinuousClock.Instant?
    init(wait: Duration = .milliseconds(250), quiet: Duration = .seconds(1)) {
        self.wait = wait
        self.quiet = quiet
    }
    func reopened(_ action: @escaping @MainActor () -> Void) {
        let owed = owedUntil.map { ContinuousClock.now < $0 } ?? false
        owedUntil = nil
        if owed { return }
        pending?.cancel()
        pending = Task { [weak self, wait] in
            do { try await Task.sleep(for: wait) } catch { return }
            self?.pending = nil
            action()
        }
    }
    func clicked(_ action: () -> Void) {
        owedUntil = pending == nil ? .now + quiet : nil
        pending?.cancel()
        pending = nil
        action()
    }
}
