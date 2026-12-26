import AppKit
import LauncherCore

/// The light's one-colour marks for the menu bar, as template images macOS tints.
@MainActor
enum BrandGlyph {
    private static var marks: [String: NSImage] = [:]

    /// The mark that stays while a state lasts.
    static func menuBar(_ state: LightState) -> NSImage { image(BrandAsset.menuBarMarks(state).last!) }
    /// The marks shown for a moment on the way into a state.
    static func leadIn(_ state: LightState) -> [NSImage] { BrandAsset.menuBarMarks(state).dropLast().map(image) }

    private static func image(_ name: String) -> NSImage {
        if let kept = marks[name] { return kept }
        let image = NSImage(size: NSSize(width: 18, height: 18))
        for file in [name, name + "@2x"] {
            if let url = BrandAsset.url(file, "png"), let representation = NSImageRep(contentsOf: url) {
                representation.size = image.size
                image.addRepresentation(representation)
            }
        }
        image.isTemplate = true
        marks[name] = image
        return image
    }

    /// The mark at rest with the download arrow of an update the person can install, in the free
    /// corner under the lantern.
    static let offered: NSImage = {
        let mark = menuBar(.calm)
        let symbol = NSImage(systemSymbolName: "arrow.down.circle.fill", accessibilityDescription: nil)?
            .withSymbolConfiguration(NSImage.SymbolConfiguration(pointSize: 6, weight: .bold))
        let image = NSImage(size: mark.size, flipped: false) { rect in
            mark.draw(in: rect)
            if let symbol {
                // Of a fixed size, because a symbol's own differs between versions of macOS.
                symbol.draw(in: NSRect(x: rect.maxX - 7.5, y: rect.minY + 1, width: 7.5, height: 7.5))
            }
            return true
        }
        image.isTemplate = true
        return image
    }()
}

/// Shows the state on the menu-bar button as its picture and its spoken label, never as a
/// tooltip. macOS can leave a status item's tooltip drawn on the desktop, away from the bar,
/// when the item sits in a collapsed or overflowing menu bar, and the state changes all
/// through a scan; the mark and the panel already show it.
///
/// A change of state plays its lead-in once, a tenth of a second a picture, and then the mark rests: a
/// picture that kept moving in the menu bar would pull at the eye all through a scan.
@MainActor
final class MenuBarIcon {
    static let moment: Duration = .milliseconds(110)
    private var shown: LightState?
    /// The picture that stays once nothing is playing.
    private var rest: NSImage?
    private var change: Task<Void, Never>?
    private let reduceMotion: () -> Bool

    init(reduceMotion: @escaping () -> Bool = { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }) {
        self.reduceMotion = reduceMotion
    }

    func show(_ state: LightState, updateOffered: Bool, label: String, on button: NSButton) {
        button.setAccessibilityLabel(label)
        button.toolTip = nil
        rest = state == .calm && updateOffered ? BrandGlyph.offered : BrandGlyph.menuBar(state)
        let changed = shown != nil && shown != state
        // A refresh in the same state leaves a change that is still playing to end by itself.
        if !changed, change != nil { return }
        shown = state
        change?.cancel()
        change = nil
        guard changed, !reduceMotion() else { button.image = rest; return }
        change = Task { [weak self, weak button] in
            for image in BrandGlyph.leadIn(state) {
                button?.image = image
                try? await Task.sleep(for: Self.moment)
                if Task.isCancelled { return }
            }
            button?.image = self?.rest
            self?.change = nil
        }
    }
    /// Returns once the mark rests.
    func settled() async { await change?.value }
}
