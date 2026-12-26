import AppKit
import LauncherCore
import SwiftUI

/// The light in colour, one point a square. It moves only while it is on screen, and holds one
/// frame under Reduce Motion.
///
/// It stands on the window itself, dark or light, with nothing around it but its glow. A light window
/// adds a soft shadow; on a dark one that would be a hole in the light.
struct LightView: View {
    let state: LightState
    /// Lifts the lantern once on coming to rest, for work the person waited for.
    var greets = false
    /// Whether to hold still; nil follows the Mac's Reduce Motion.
    var holdsStill: Bool?
    /// Hears each frame as it is drawn, so a test can see that a closed panel draws none.
    var drew: (Int) -> Void = { _ in }
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var systemReducesMotion
    @ViewState private var arrival = Arrival()
    /// A closed popover keeps its views without `onDisappear`, and a timeline in them keeps running.
    @ViewState private var visible = false

    /// When the light came into its state, and how it does so.
    private struct Arrival {
        var state: LightState?
        var date = Date.now
        var script: LightScript?
    }

    var body: some View {
        let reduceMotion = holdsStill ?? systemReducesMotion
        let script = arrival.state == state ? arrival.script : LightScript(from: nil, to: state)
        TimelineView(Moments(script: reduceMotion || !visible ? nil : script, since: arrival.date)) { timeline in
            let index = reduceMotion || arrival.state != state ? script?.still
                : script?.frame(after: timeline.date.timeIntervalSince(arrival.date)).index
            if let index, let frame = drawn(index) {
                Image(nsImage: frame).interpolation(.none).resizable()
            }
        }
        .frame(width: LightFrames.size.width, height: LightFrames.size.height)
        .background {
            if scheme == .light, let shadow = LightFrames.shadow { Image(nsImage: shadow).interpolation(.none).resizable() }
        }
        .background(WindowSight { visible = $0 })
        .onChange(of: state, initial: true) { old, new in
            let script = LightScript(from: arrival.state == nil ? nil : old, to: new, greets: greets)
            arrival = Arrival(state: new, date: .now, script: script)
        }
    }

    private func drawn(_ index: Int) -> NSImage? {
        drew(index)
        return LightFrames.image(index)
    }
}

/// The moments the light's picture changes, so nothing is redrawn between them.
private struct Moments: TimelineSchedule {
    let script: LightScript?
    let since: Date
    func entries(from start: Date, mode: TimelineScheduleMode) -> AnyIterator<Date> {
        var next: Date? = start
        return AnyIterator {
            guard let moment = next else { return nil }
            // A hair past the change, so rounding never lands on the frame before it.
            next = script?.frame(after: moment.timeIntervalSince(since)).next.map { moment.addingTimeInterval($0 + 0.001) }
            return moment
        }
    }
}

/// Says whether the window it is in is open. A popover or a window the app keeps goes on holding its
/// views while it is closed.
private struct WindowSight: NSViewRepresentable {
    let changed: @MainActor (Bool) -> Void
    func makeNSView(context: Context) -> Watcher { Watcher(changed) }
    func updateNSView(_ view: Watcher, context: Context) {}

    final class Watcher: NSView {
        private let changed: @MainActor (Bool) -> Void
        private var observation: NSKeyValueObservation?
        private var open: Bool?
        init(_ changed: @escaping @MainActor (Bool) -> Void) {
            self.changed = changed
            super.init(frame: .zero)
        }
        required init?(coder: NSCoder) { nil }
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            observation = window?.observe(\.isVisible) { [weak self] _, _ in
                MainActor.assumeIsolated { self?.look() }
            }
            look()
        }
        private func look() {
            let now = window?.isVisible == true
            guard now != open else { return }
            open = now
            // Not in the middle of the layout that moved the view.
            Task { @MainActor [changed] in changed(now) }
        }
    }
}

/// The sheet's frames, cut once.
@MainActor
enum LightFrames {
    static let size: CGSize = LightSheet.shipped.map { CGSize(width: $0.frame.width, height: $0.frame.height) } ?? .zero
    private static let sheet = BrandAsset.url("light", "png").flatMap(NSImageRep.init(contentsOf:))?
        .cgImage(forProposedRect: nil, context: nil, hints: nil)
    static let shadow = BrandAsset.url("light-shadow", "png").flatMap(NSImage.init(contentsOf:))
    private static var cut: [Int: NSImage] = [:]

    static func image(_ index: Int) -> NSImage? {
        if let kept = cut[index] { return kept }
        guard let frame = sheet?.cropping(to: CGRect(x: CGFloat(index) * size.width, y: 0, width: size.width, height: size.height)) else { return nil }
        let image = NSImage(cgImage: frame, size: size)
        cut[index] = image
        return image
    }
}
