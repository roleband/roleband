import Darwin
import Foundation

/// An engine alert, which the app shows as a notification.
public struct EngineAlert: Equatable, Sendable {
    public let title: String
    public let message: String
    public let subtitle: String?
    /// The dashboard path a click opens, or nil for the app itself.
    public let opens: String?
    public let createdAt: Date

    public init(title: String, message: String, subtitle: String? = nil, opens: String? = nil, createdAt: Date) {
        self.title = title
        self.message = message
        self.subtitle = subtitle
        self.opens = opens
        self.createdAt = createdAt
    }
    /// An old alert is no longer news: the engine stopped before the app took it, or the person
    /// answered macOS's permission question much later.
    public func isStale(at now: Date) -> Bool { now.timeIntervalSince(createdAt) > EngineAlerts.maxAge }
}

/// Alerts the engine leaves for the app: the app names a folder in the engine's environment, and
/// every engine process writes one JSON file there per alert (`backend/tracker/osnotify.py`), whole
/// and under a name that sorts by when it was written. The app takes them on its own clock, so an
/// alert reaches the screen even while the engine's API does not answer, which is one of the things
/// an alert reports. The format is `launcher/windows/contracts/engine-alerts.json`, which the
/// Windows app reads too.
public enum EngineAlerts {
    public static let variable = "ROLEBAND_ALERTS_DIR"
    static let format = 1
    static let maxAge: TimeInterval = 3600
    /// At most this many alerts come from one look; the rest are dropped rather than stacked.
    static let maxShown = 3
    /// The largest alert file read; the engine keeps its alerts within it.
    static let maxBytes = 16 * 1024

    public static func folder(_ data: URL) -> URL { data.appendingPathComponent("alerts") }

    /// Takes every alert waiting in `folder`, oldest first, and deletes its file. An alert whose
    /// file cannot be deleted is not returned, so it is not shown again on every look; a malformed
    /// or stale one is deleted unshown.
    public static func take(_ folder: URL, now: Date = Date()) -> [EngineAlert] {
        var taken: [EngineAlert] = []
        for name in names(folder) {
            let file = folder.appendingPathComponent(name)
            let data = read(file)
            // `unlink` removes a file only, never a folder and what is in it.
            guard unlink(file.path) == 0 else { continue }
            if taken.count < maxShown, let data, let alert = parse(data, now: now) { taken.append(alert) }
        }
        return taken
    }

    /// Whether anything waits in `folder`. It reads no alert.
    public static func waiting(_ folder: URL) -> Bool { !names(folder).isEmpty }

    private static func names(_ folder: URL) -> [String] {
        let names = (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
        return names.filter { $0.hasSuffix(".json") && !$0.hasPrefix(".") }.sorted()
    }

    private static func read(_ file: URL) -> Data? {
        guard let handle = try? FileHandle(forReadingFrom: file) else { return nil }
        defer { try? handle.close() }
        guard let data = try? handle.read(upToCount: maxBytes + 1), data.count <= maxBytes else { return nil }
        return data
    }

    private struct Record: Decodable {
        let format: Int
        let title: String
        let message: String
        let subtitle: String?
        let opens: String?
        let created_at: String
    }

    /// The alert a file holds, or nil for one in another format, without words, or stale.
    static func parse(_ data: Data, now: Date) -> EngineAlert? {
        guard let record = try? JSONDecoder().decode(Record.self, from: data), record.format == format,
              !blank(record.title), !blank(record.message), let created = Stamp.date(record.created_at) else { return nil }
        let alert = EngineAlert(title: record.title, message: record.message,
                                subtitle: record.subtitle.flatMap { blank($0) ? nil : $0 },
                                opens: record.opens.flatMap { BrowserRoute.isPage($0) ? $0 : nil }, createdAt: created)
        return alert.isStale(at: now) ? nil : alert
    }
    private static func blank(_ text: String) -> Bool { text.allSatisfy(\.isWhitespace) }
}
