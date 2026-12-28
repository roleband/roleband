import Foundation

/// What the app's light shows, in the menu bar and in the panel. The raw value names its files.
public enum LightState: String, CaseIterable, Sendable {
    /// At rest.
    case calm
    /// Starting, scanning or updating.
    case looking
    /// Paused, waiting or queued.
    case asleep
    /// Something the person has to see: a hold that needs them, or no engine.
    case needsYou = "needs-you"
}

public enum BrandAsset {
    /// A file `brand/write_icons.py` writes into this module's resources.
    public static func url(_ name: String, _ type: String) -> URL? {
        (LauncherCopy.resources(in: .main) ?? .module).url(forResource: name, withExtension: type)
    }
    /// The menu bar's marks for a state, as the names of their files: what shows for a moment on the
    /// way into it, then the mark that stays.
    public static func menuBarMarks(_ state: LightState) -> [String] {
        let leadIn = (1...).lazy.map { "menu-bar-\(state.rawValue)-from-\($0)-18" }.prefix { url($0, "png") != nil }
        return Array(leadIn) + ["menu-bar-\(state.rawValue)-18"]
    }
    /// The calm mark with a download arrow beside it, as the name of its files.
    public static let updateMark = "menu-bar-update-18"
}

/// The light's movements: one picture with every frame side by side, and the clips that play from it.
public struct LightSheet: Decodable, Sendable {
    public struct Size: Decodable, Sendable, Equatable { public let width: Int, height: Int }
    public struct Clip: Decodable, Sendable {
        public struct Frame: Decodable, Sendable, Equatable {
            public let index: Int
            public let seconds: TimeInterval
            public init(from decoder: Decoder) throws {
                var pair = try decoder.unkeyedContainer()
                index = try pair.decode(Int.self)
                seconds = try pair.decode(TimeInterval.self) / 1000
            }
        }
        public let frames: [Frame]
        public let loop: Bool
        /// The frame that says the same without moving.
        public let still: Int
    }
    public let frame: Size
    public let clips: [String: Clip]

    public static let shipped: LightSheet? = BrandAsset.url("light", "json")
        .flatMap { try? Data(contentsOf: $0) }.flatMap { try? JSONDecoder().decode(LightSheet.self, from: $0) }
}

/// What the light does on arriving in a state: the movements that lead there, then how it stays.
public struct LightScript: Sendable {
    /// The clip each state keeps.
    static func rest(_ state: LightState) -> String {
        switch state {
        case .calm: "calm"
        case .looking: "look"
        case .asleep: "asleep"
        case .needsYou: "needs-you"
        }
    }
    private let opening: [LightSheet.Clip.Frame]
    private let resting: LightSheet.Clip
    /// The frame for a person who asked for less motion, and for a picture taken of the app.
    public var still: Int { resting.still }

    /// `from` is nil when the light is first drawn: it is then already in its state. `greets` has it
    /// lift its lantern once on coming to rest, for work the person waited for.
    public init?(from: LightState?, to: LightState, greets: Bool = false, sheet: LightSheet? = .shipped) {
        guard let sheet, let resting = sheet.clips[Self.rest(to)] else { return nil }
        self.resting = resting
        var names: [String] = []
        if let from, from != to {
            if to == .asleep { names = ["settle"] } else if from == .asleep { names = ["wake"] }
            if greets && to == .calm { names.append("greet") }
        }
        opening = names.flatMap { sheet.clips[$0]?.frames ?? [] }
    }

    /// The frame to draw this long after arriving, and how long until the next one; nil once nothing
    /// more will change.
    public func frame(after elapsed: TimeInterval) -> (index: Int, next: TimeInterval?) {
        var left = max(0, elapsed)
        for frame in opening {
            if left < frame.seconds { return (frame.index, frame.seconds - left) }
            left -= frame.seconds
        }
        let length = resting.frames.reduce(0) { $0 + $1.seconds }
        guard resting.loop, length > 0 else { return (resting.still, nil) }
        left = left.truncatingRemainder(dividingBy: length)
        for frame in resting.frames {
            if left < frame.seconds { return (frame.index, frame.seconds - left) }
            left -= frame.seconds
        }
        return (resting.frames[0].index, resting.frames[0].seconds)
    }
}
