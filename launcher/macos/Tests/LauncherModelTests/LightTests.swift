import AppKit
import SwiftUI
import Testing
@testable import LauncherCore
@testable import RoleBandLauncher

private let installation = Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58241","version":"0.1.0","format":1}"#.utf8)

/// An engine that gives one answer, or none.
private func answering(_ status: [String: Any]?) throws -> @Sendable (Installation) async throws -> VerifiedStatus {
    let fields = try status.map { try JSONSerialization.data(withJSONObject: $0) }
    return { installation in
        guard let fields else { throw ConnectionProblem.unavailable }
        var identity = try JSONSerialization.jsonObject(with: JSONEncoder().encode(installation)) as! [String: Any]
        identity["status"] = ["observed_at": "2026-10-31T12:00:00Z", "attention": [], "model": "ready"]
            .merging(try JSONSerialization.jsonObject(with: fields) as! [String: Any]) { $1 }
        identity["scan"] = ["in_flight": [], "last_companies": 42, "last_new_roles": 18, "last_postings": 712, "last_stopped": false] as [String: Any]
        return try StatusClient.decode(JSONSerialization.data(withJSONObject: ["db": "ok", "launcher": identity]), status: 200, installation: installation)
    }
}

@MainActor
private func model(host: OwnedEngineSnapshot? = nil, status: [String: Any]?) throws -> LauncherModel {
    let known = try JSONDecoder().decode(Installation.self, from: installation)
    let preferences = UserDefaults.scratch("light-test")
    preferences.set(SetupStep.connection.id, forKey: "setupStep")
    let service = host.map { snapshot in OwnedEngineService(start: {}, restart: {}, stop: {}, snapshot: { snapshot }) }
    return LauncherModel(installation: .fixed(known), ownedEngine: service, readStatus: try answering(status), preferences: preferences)
}

// MARK: - from what the app knows to what the light shows

@MainActor
@Test func theLightShowsWhatTheEngineSaysAndNewRolesLightNothing() async throws {
    // Every reply also reports 18 new roles from the last scan.
    let cases: [(status: [String: Any], light: LightState)] = [
        (["activity": "idle"], .calm),
        (["activity": "a-word-from-a-newer-engine"], .calm),
        (["activity": "scanning"], .looking),
        (["activity": "updating"], .looking),
        (["activity": "idle", "queued": "scan"], .asleep),
        (["activity": "idle", "hold": ["kind": "waiting", "reason": "waiting_for_mains"]], .asleep),
        (["activity": "idle", "hold": ["kind": "attention", "reason": "schema_pending"]], .needsYou),
        // What needs the person outranks a scan that still runs.
        (["activity": "scanning", "hold": ["kind": "attention", "reason": "model_missing"]], .needsYou),
        // A scan that runs outranks what waits behind it.
        (["activity": "scanning", "queued": "scan"], .looking),
    ]
    for item in cases {
        let model = try model(status: item.status)
        await model.refreshAndWait()
        #expect(model.verified != nil && model.light == item.light, "\(item.status)")
        model.stop()
    }
}

@MainActor
@Test func theLightLooksForAnEngineOnItsWayAndNeedsThePersonForOneThatIsGone() async throws {
    let connecting = try model(status: ["activity": "idle"])
    #expect(connecting.light == .looking, "nothing is wrong before the first answer")
    connecting.stop()
    let silent = try model(status: nil)
    await silent.refreshAndWait()
    #expect(silent.light == .needsYou)
    silent.stop()
    for (state, light) in [(HostState.starting, LightState.looking), (.backingOff(until: 10), .looking),
                           (.needsAttention, .needsYou), (.stopped, .needsYou), (.running, .calm)] {
        let model = try model(host: OwnedEngineSnapshot(state: state), status: ["activity": "idle"])
        await model.launchAndWait()
        await model.refreshHost()
        await model.refreshAndWait()
        #expect(model.light == light, "\(state)")
        model.stop()
    }
}

@MainActor
@Test func getReadySleepsUntilAPartIsDoneThenLooksUntilEveryPartIs() async throws {
    func part(_ database: String, _ model: String, _ service: String, reason: String? = nil) -> EnginePreparation {
        EnginePreparation(database: database, model: model, service: service, downloadedBytes: 0, totalBytes: 100, tier: nil, reason: reason, format: 1)
    }
    let cases: [(preparation: EnginePreparation, state: HostState, light: LightState)] = [
        (part("creating", "waiting", "starting"), .starting, .asleep),
        (part("ready", "waiting", "starting"), .starting, .looking),
        (part("creating", "ready", "starting"), .starting, .looking),
        // Continue is offered, and the model still downloads.
        (part("ready", "downloading", "ready"), .running, .looking),
        (part("ready", "ready", "ready"), .running, .calm),
        (part("ready", "unused", "ready"), .running, .calm),
        (part("ready", "waiting", "ready", reason: "offline"), .running, .calm),
        (part("failed", "waiting", "starting"), .needsAttention, .needsYou),
    ]
    for item in cases {
        let model = try model(host: OwnedEngineSnapshot(state: item.state, preparation: item.preparation), status: ["activity": "idle"])
        await model.launchAndWait()
        await model.refreshHost()
        await model.refreshAndWait()
        #expect(model.preparationLight == item.light, "\(item.preparation)")
        // Continue is offered while the model waits for a connection, but that is nothing to be glad about.
        #expect(model.preparationGreets == item.preparation.modelComplete, "\(item.preparation)")
        model.stop()
    }
}

// MARK: - the movements

@Test func theLightIsAlreadyInItsStateWhenFirstDrawn() throws {
    for state in LightState.allCases {
        let script = try #require(LightScript(from: nil, to: state))
        let clip = try #require(LightSheet.shipped?.clips[LightScript.rest(state)])
        #expect(script.frame(after: 0).index == (clip.loop ? clip.frames[0].index : clip.still))
        #expect(clip.frames.contains { $0.index == script.still })
    }
}

@Test func itWakesAndLiesDownOnTheWayAndGreetsOnlyWorkThePersonWaitedFor() throws {
    let sheet = try #require(LightSheet.shipped)
    func opening(_ script: LightScript?, _ count: Int) throws -> [Int] {
        let script = try #require(script)
        var elapsed: TimeInterval = 0, shown: [Int] = []
        for _ in 0..<count {
            let frame = script.frame(after: elapsed)
            shown.append(frame.index)
            elapsed += try #require(frame.next) + 0.001
        }
        return shown
    }
    func frames(_ clip: String) throws -> [Int] { try #require(sheet.clips[clip]).frames.map(\.index) }
    let wake = try frames("wake"), settle = try frames("settle"), greet = try frames("greet")
    #expect(try opening(LightScript(from: .asleep, to: .looking), wake.count + 1) == wake + [frames("look")[0]])
    #expect(try opening(LightScript(from: .looking, to: .asleep), settle.count + 1) == settle + [frames("asleep")[0]])
    #expect(try opening(LightScript(from: .looking, to: .calm, greets: true), greet.count) == greet)
    #expect(try opening(LightScript(from: .looking, to: .calm), 1) == [frames("calm")[0]])
    // Coming to rest is the only thing greeted.
    #expect(try opening(LightScript(from: .calm, to: .looking, greets: true), 1) == [frames("look")[0]])
}

@Test func itHoldsStillWhileThePersonIsNeededAndMovesOnlyWhileItsStateLasts() throws {
    let needs = try #require(LightScript(from: .calm, to: .needsYou))
    #expect(needs.frame(after: 0).next == nil && needs.frame(after: 86_400).index == needs.frame(after: 0).index)
    let calm = try #require(LightScript(from: nil, to: .calm))
    // A blink every few seconds: hours later the moment is still found, and still in the future.
    for elapsed in stride(from: 0.0, to: 7_200, by: 611.3) {
        let next = try #require(calm.frame(after: elapsed).next)
        #expect(next > 0 && next < 10)
    }
    #expect(LightScript(from: nil, to: .calm, sheet: nil) == nil)
}

@MainActor
@Test func theSheetHoldsEveryFrameItsClipsPlay() throws {
    let sheet = try #require(LightSheet.shipped)
    for (name, clip) in sheet.clips {
        for frame in clip.frames {
            let image = try #require(LightFrames.image(frame.index), "\(name) \(frame.index)")
            #expect(image.size == LightFrames.size)
        }
    }
    #expect(LightFrames.size == CGSize(width: sheet.frame.width, height: sheet.frame.height) && LightFrames.size.width > 0)
}

@MainActor private final class Drawn: ObservableObject {
    var frames: [Int] = []
    @Published var state = LightState.asleep
}
private struct Shown: View {
    @ObservedObject var drawn: Drawn
    let holdsStill: Bool
    var body: some View { LightView(state: drawn.state, holdsStill: holdsStill, drew: { drawn.frames.append($0) }) }
}

/// The panel is a popover the app keeps, so its views live on while it is closed, all day long. The
/// test says itself whether motion is reduced: a Mac that runs it may have the setting on.
@MainActor
@Test(.timeLimit(.minutes(2))) func theLightPlaysWhileItsPanelIsOpenAndNothingOnceItIsClosed() async throws {
    if let report = AppCopy.report {
        await AppCopy.runApp()
        let lines = try await panelFrames(holdsStill: false) + panelFrames(holdsStill: true)
        try lines.joined(separator: "\n").write(to: report, atomically: true, encoding: .utf8)
        return
    }
    let lines = try await AppCopy.run("theLightPlaysWhileItsPanelIsOpenAndNothingOnceItIsClosed")
    let frames = lines.map { line in line.split(separator: " ").dropFirst().compactMap { Int($0) } }
    try #require(frames.count == 8, "\(lines)")
    #expect(Set(frames[0]).count > 1, "the open panel shows one picture: \(lines)")
    #expect(frames[1].isEmpty, "a closed panel drew: \(lines)")
    #expect(frames[2].count <= 3, "a closed panel played the way into a new state: \(lines)")
    #expect(Set(frames[3]).count > 1, "opened again, it shows one picture: \(lines)")
    // Under Reduce Motion each state is one picture, open or closed.
    let clips = try #require(LightSheet.shipped).clips
    let asleep = try #require(clips["asleep"]).still, looking = try #require(clips["look"]).still
    #expect(Set(frames[4]) == [asleep] && frames[5].isEmpty, "\(lines)")
    #expect(Set(frames[6]) == [looking] && Set(frames[7]).isSubset(of: [looking]), "\(lines)")
}

/// The frames the panel draws while it is open, closed, closed as the state changes, and open again.
@MainActor
private func panelFrames(holdsStill: Bool) async throws -> [String] {
    let drawn = Drawn()
    let popover = NSPopover()
    popover.animates = false
    // Asleep changes its picture most often of the states that rest: every 0.8 seconds.
    popover.contentViewController = NSHostingController(rootView: Shown(drawn: drawn, holdsStill: holdsStill))
    let window = NSWindow(contentRect: NSRect(x: 40, y: 40, width: 80, height: 40), styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.orderFront(nil)
    defer { popover.close(); window.close() }
    var lines: [String] = []
    func watch(_ name: String, seconds: Double, untilItMoves: Bool = false, after start: () -> Void = {}) async throws {
        drawn.frames = []
        start()
        let end = Date.now.addingTimeInterval(seconds)
        while Date.now < end, !(untilItMoves && Set(drawn.frames).count > 1) { try await Task.sleep(for: .milliseconds(50)) }
        lines.append(([name] + drawn.frames.map(String.init)).joined(separator: " "))
    }
    func open() { popover.show(relativeTo: window.contentView!.bounds, of: window.contentView!, preferredEdge: .maxY) }
    try await watch("open", seconds: holdsStill ? 2 : 15, untilItMoves: true, after: open)
    popover.close()
    try await Task.sleep(for: .milliseconds(400))
    try await watch("closed", seconds: 2)
    // A scan starts meanwhile: the picture is put right for the next open, and waking is not played.
    try await watch("changed", seconds: 1.5) { drawn.state = .looking }
    try await watch("reopened", seconds: holdsStill ? 2 : 15, untilItMoves: true, after: open)
    return lines
}

/// Nothing is drawn around the light, so it belongs to the window it is on, and only a light window
/// lays a shadow under it.
@MainActor
@Test func theLightStandsOnTheWindowItselfWithAShadowOnlyOnALightOne() throws {
    func drawn(_ scheme: ColorScheme) throws -> NSBitmapImageRep {
        let view = NSHostingView(rootView: LightView(state: .calm).environment(\.colorScheme, scheme))
        view.frame = NSRect(origin: .zero, size: LightFrames.size)
        view.layoutSubtreeIfNeeded()
        let bitmap = try #require(NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(LightFrames.size.width), pixelsHigh: Int(LightFrames.size.height),
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0))
        view.cacheDisplay(in: view.bounds, to: bitmap)
        return bitmap
    }
    let dark = try drawn(.dark), light = try drawn(.light)
    let right = dark.pixelsWide - 1, bottom = dark.pixelsHigh - 1
    for bitmap in [dark, light] {
        for (x, y) in [(0, 0), (right, 0), (0, bottom), (right, bottom)] { #expect(bitmap.colorAt(x: x, y: y)?.alphaComponent == 0, "\(x), \(y)") }
        #expect(bitmap.colorAt(x: 19, y: 30)?.alphaComponent == 1, "he is there")
    }
    // The row of the ground, under his middle.
    let under = { (bitmap: NSBitmapImageRep) in try #require(bitmap.colorAt(x: 19, y: 46)?.usingColorSpace(.deviceRGB)) }
    #expect(try under(light).alphaComponent > under(dark).alphaComponent + 0.1)
    #expect(try under(light).redComponent < under(dark).redComponent - 0.1)
}

// MARK: - the menu bar

@MainActor
private func pixels(_ image: NSImage) throws -> [CGFloat] {
    let bitmap = try #require(NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 36, pixelsHigh: 36, bitsPerSample: 8,
        samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0))
    bitmap.size = image.size
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
    image.draw(in: NSRect(origin: .zero, size: image.size))
    NSGraphicsContext.restoreGraphicsState()
    return (0..<36 * 36).map { bitmap.colorAt(x: $0 % 36, y: $0 / 36)?.alphaComponent ?? 0 }
}

@MainActor
@Test func everyStateHasItsOwnMarkThatMacOSCanTintAtBothDensities() throws {
    var seen: [[CGFloat]] = []
    for state in LightState.allCases {
        for image in [BrandGlyph.menuBar(state)] + BrandGlyph.leadIn(state) {
            #expect(image.isTemplate && image.size == NSSize(width: 18, height: 18))
            #expect(Set(image.representations.map(\.pixelsWide)) == [18, 36], "\(state)")
        }
        #expect(!BrandGlyph.leadIn(state).isEmpty)
        let mark = try pixels(BrandGlyph.menuBar(state))
        #expect(mark.contains { $0 > 0.9 } && !seen.contains(mark), "\(state)")
        seen.append(mark)
    }
}

@MainActor
@Test func anOfferedUpdateSitsBesideTheLightAndLeavesItWhole() throws {
    #expect(BrandGlyph.offered.isTemplate && BrandGlyph.offered.size == NSSize(width: 18, height: 18))
    #expect(Set(BrandGlyph.offered.representations.map(\.pixelsWide)) == [18, 36])
    let plain = try pixels(BrandGlyph.menuBar(.calm)), offered = try pixels(BrandGlyph.offered)
    var arrow = 0
    for index in plain.indices where plain[index] != offered[index] {
        // The bitmap's rows run top down: the arrow is in the lower right.
        #expect(index % 36 >= 20 && index / 36 >= 16, "the arrow reaches \(index % 36), \(index / 36)")
        #expect(plain[index] < 0.1, "the arrow covers the light at \(index % 36), \(index / 36)")
        arrow += 1
    }
    #expect(arrow > 20)
}

@MainActor
@Test func aChangeOfStatePlaysOnceAndThenTheMarkRests() async {
    let button = NSButton(), icon = MenuBarIcon(reduceMotion: { false })
    icon.show(.calm, updateOffered: false, label: "RoleBand: Ready", on: button)
    #expect(button.image === BrandGlyph.menuBar(.calm), "a mark first drawn is already in its state")
    icon.show(.looking, updateOffered: false, label: "RoleBand: Scanning…", on: button)
    // The words never wait for the picture.
    #expect(button.accessibilityLabel() == "RoleBand: Scanning…")
    await Task.yield()
    // The scan's next reading arrives while the light starts, and does not cut it short.
    icon.show(.looking, updateOffered: false, label: "RoleBand: Scanning…", on: button)
    #expect(button.image !== BrandGlyph.menuBar(.looking))
    await icon.settled()
    #expect(button.image === BrandGlyph.menuBar(.looking))
    icon.show(.looking, updateOffered: false, label: "RoleBand: Adding the last roles", on: button)
    #expect(button.image === BrandGlyph.menuBar(.looking), "the same state plays nothing")
}

@MainActor
@Test func aStateThatChangesAgainWhileOnePlaysEndsOnTheLast() async {
    let button = NSButton(), icon = MenuBarIcon(reduceMotion: { false })
    icon.show(.calm, updateOffered: false, label: "", on: button)
    icon.show(.looking, updateOffered: false, label: "", on: button)
    icon.show(.asleep, updateOffered: false, label: "", on: button)
    await icon.settled()
    #expect(button.image === BrandGlyph.menuBar(.asleep))
    icon.show(.calm, updateOffered: false, label: "", on: button)
    // An update is offered while the mark is on its way to rest.
    icon.show(.calm, updateOffered: true, label: "", on: button)
    await icon.settled()
    #expect(button.image === BrandGlyph.offered)
    // Any other state needs the person sooner than the update does.
    let still = MenuBarIcon(reduceMotion: { true })
    still.show(.calm, updateOffered: true, label: "", on: button)
    still.show(.needsYou, updateOffered: true, label: "", on: button)
    #expect(button.image === BrandGlyph.menuBar(.needsYou), "with Reduce Motion the mark changes at once")
}
