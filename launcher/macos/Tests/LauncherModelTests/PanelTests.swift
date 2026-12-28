import AppKit
import Foundation
import SwiftUI
import Testing
@testable import LauncherCore
@testable import RoleBandLauncher

private func release(_ version: String) -> Data {
    try! JSONSerialization.data(withJSONObject: ["tag_name": "v" + version,
        "html_url": "https://github.com/roleband/roleband/releases/tag/v" + version,
        "body": "", "draft": false, "prerelease": false,
        "assets": ReleaseFiles.all(version).map { ["name": $0, "state": "uploaded"] }])
}

@MainActor private func preferences() -> UserDefaults {
    .scratch("launcher-panel")
}

/// An engine whose scan the test starts and ends, behind a registration the model reads.
private actor Engine {
    var scanning = false
    func set(scanning: Bool) { self.scanning = scanning }
    func read(_ installation: Installation) throws -> VerifiedStatus {
        var identity = try JSONSerialization.jsonObject(with: JSONEncoder().encode(installation)) as! [String: Any]
        identity["status"] = ["observed_at": "2026-10-31T12:00:00Z", "activity": scanning ? "scanning" : "idle",
                              "attention": [], "model": "ready"]
        return try StatusClient.decode(JSONSerialization.data(withJSONObject: [
            "db": "ok", "launcher": identity, "running": scanning, "manual_sync_running": scanning, "manual_queued": [],
        ]), status: 200, installation: installation)
    }
}

@MainActor private final class HandOffs {
    var plans: [UpdatePlan] = []
}

/// Operations that download and stage at once and record the hand-over instead of quitting.
@MainActor private func operations(home: URL, handOffs: HandOffs) -> UpdateInstallerOperations {
    UpdateInstallerOperations(reserve: { 0 }, download: { version, _, _ in
        let artifact = VerifiedArtifact(version: version, commit: String(repeating: "b", count: 40),
                                        imageName: "RoleBand-\(version)-macOS-arm64.dmg", bytes: 1, sha256: String(repeating: "d", count: 64))
        return DownloadedUpdate(artifact: artifact, image: home.appendingPathComponent(artifact.imageName))
    }, prepare: { _ in
        let trust = InstalledUpdateIdentity(version: "0.1.0", commit: String(repeating: "a", count: 40),
                                            publicKey: Data(repeating: 7, count: 32), certificateSHA256: String(repeating: "c", count: 64))
        return try UpdatePlan(id: UUID(), installed: home.appendingPathComponent("Applications/RoleBand.app"), home: home,
                              trust: trust, to: "0.1.1", toCommit: String(repeating: "b", count: 40), parent: getpid())
    }, discard: { _ in }, handOff: { handOffs.plans.append($0) })
}

@MainActor @Test func theUpdateWindowSwitchStartsOnAndKeepsTheChoiceTheNoticesSwitchLeft() async throws {
    let fresh = LauncherUpdates(preferences: preferences(), fetch: { release("0.1.1") }, authenticate: { _ in nil })
    #expect(fresh.showsWindow)
    fresh.stop()

    // Someone who turned desktop notices off before the window replaced them keeps it off.
    let defaults = preferences()
    defaults.set(false, forKey: "updateNotices")
    let earlier = LauncherUpdates(preferences: defaults, fetch: { release("0.1.1") }, authenticate: { _ in nil })
    #expect(!earlier.showsWindow)
    earlier.setShowsWindow(true)
    earlier.stop()
    let restored = LauncherUpdates(preferences: defaults, fetch: { release("0.1.1") }, authenticate: { _ in nil })
    #expect(restored.showsWindow)
    restored.stop()
}

private final class PanelClock: @unchecked Sendable {
    var now = Date(timeIntervalSince1970: 1_800_000_000)
}

@MainActor @Test func aFailedUpdateSetAsideWithLaterOpensItsWindowAgainAfterThreeDays() async throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("panel-\(UUID().uuidString)")
    defer { try? FileManager.default.removeItem(at: root) }
    let clock = PanelClock()
    let defaults = preferences()
    defaults.set(true, forKey: "setupCompleted")
    let updates = LauncherUpdates(preferences: defaults, fetch: { release("0.1.1") }, now: { clock.now }, authenticate: { _ in nil })
    let model = LauncherModel(launcherVersion: "0.1.0", preferences: defaults, updates: updates,
                              installOperations: operations(home: root, handOffs: HandOffs()))
    defer { model.stop(); updates.stop() }
    await updates.checkManuallyAndWait()
    try #require(model.installer).show(.failed(.download), version: "0.1.1")
    #expect(model.updateFound("0.1.1", automatic: true))
    updates.later("0.1.1")
    clock.now = clock.now.addingTimeInterval(3 * 86400 - 1)
    #expect(!model.updateFound("0.1.1", automatic: true))
    clock.now = clock.now.addingTimeInterval(1)
    #expect(model.updateFound("0.1.1", automatic: true))
}

/// A signed important mark brings the window back a day after Later, while an unmarked offer waits
/// three. The person's switch still holds it closed.
@MainActor @Test func anImportantOfferOpensItsWindowADayAfterLaterUnlessSwitchedOff() async throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("panel-\(UUID().uuidString)")
    defer { try? FileManager.default.removeItem(at: root) }
    let clock = PanelClock()
    let defaults = preferences()
    defaults.set(true, forKey: "setupCompleted")
    let listing = try JSONSerialization.data(withJSONObject: ["tag_name": "v0.1.1",
        "html_url": "https://github.com/roleband/roleband/releases/tag/v0.1.1", "body": "", "draft": false, "prerelease": false,
        "assets": (ReleaseFiles.all("0.1.1") + [ReleaseFiles.important("0.1.1")]).map { ["name": $0, "state": "uploaded"] }])
    let updates = LauncherUpdates(preferences: defaults, fetch: { listing }, now: { clock.now }, authenticate: { _ in nil },
                                  important: { $0 == "0.1.1" })
    let model = LauncherModel(launcherVersion: "0.1.0", preferences: defaults, updates: updates,
                              installOperations: operations(home: root, handOffs: HandOffs()))
    defer { model.stop(); updates.stop() }
    await updates.checkManuallyAndWait()
    #expect(updates.offered?.important == true)
    updates.later("0.1.1")
    clock.now = clock.now.addingTimeInterval(86400 - 1)
    #expect(!model.opensUpdateWindow(for: "0.1.1", automatic: true))
    clock.now = clock.now.addingTimeInterval(1)
    #expect(model.opensUpdateWindow(for: "0.1.1", automatic: true))
    updates.setShowsWindow(false)
    #expect(!model.opensUpdateWindow(for: "0.1.1", automatic: true))
}

@MainActor @Test func onlyADailyFindOpensTheUpdateWindowAndNeverDuringSetupAnUpdateOrWhenSwitchedOff() async throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("panel-\(UUID().uuidString)")
    defer { try? FileManager.default.removeItem(at: root) }
    func offered(setupCompleted: Bool = true, mode: LaunchMode = .owned(leftover: nil)) async -> (LauncherModel, LauncherUpdates) {
        let defaults = preferences()
        defaults.set(setupCompleted, forKey: "setupCompleted")
        let updates = LauncherUpdates(preferences: defaults, fetch: { release("0.1.1") }, authenticate: { _ in nil })
        let model = LauncherModel(mode: mode, launcherVersion: "0.1.0", preferences: defaults, updates: updates,
                                  installOperations: operations(home: root, handOffs: HandOffs()))
        await updates.checkManuallyAndWait()
        return (model, updates)
    }

    let (model, updates) = await offered()
    defer { model.stop(); updates.stop() }
    #expect(model.opensUpdateWindow(for: "0.1.1", automatic: true))
    // Check now answers in About; a version that is no longer the offer opens nothing.
    #expect(!model.opensUpdateWindow(for: "0.1.1", automatic: false))
    #expect(!model.opensUpdateWindow(for: "0.1.2", automatic: true))
    updates.setShowsWindow(false)
    #expect(!model.opensUpdateWindow(for: "0.1.1", automatic: true))
    updates.setShowsWindow(true)
    model.setSetupVisible(true)
    #expect(!model.opensUpdateWindow(for: "0.1.1", automatic: true))
    model.setSetupVisible(false)
    #expect(model.opensUpdateWindow(for: "0.1.1", automatic: true))
    updates.later("0.1.1")
    #expect(!model.opensUpdateWindow(for: "0.1.1", automatic: true))

    // A find held back by setup opens once setup closes, not a day later; a manual find is never held.
    let (held, heldUpdates) = await offered()
    defer { held.stop(); heldUpdates.stop() }
    held.setSetupVisible(true)
    #expect(!held.updateFound("0.1.1", automatic: false) && !held.heldUpdateWindowOpens())
    #expect(!held.updateFound("0.1.1", automatic: true) && !held.heldUpdateWindowOpens())
    held.setSetupVisible(false)
    #expect(held.heldUpdateWindowOpens() && !held.heldUpdateWindowOpens())
    #expect(held.updateFound("0.1.1", automatic: true))

    // A running update holds a find back and lets it open once cancelled; a failed one does not
    // hold the offer back, so it can come again after Later.
    let (updating, updatingUpdates) = await offered()
    defer { updating.stop(); updatingUpdates.stop() }
    let installer = try #require(updating.installer)
    installer.show(.downloading(received: 1, total: 2), version: "0.1.1")
    #expect(!updating.updateFound("0.1.1", automatic: true) && !updating.heldUpdateWindowOpens())
    installer.cancel()
    #expect(updating.heldUpdateWindowOpens())
    installer.show(.failed(.download), version: "0.1.1")
    #expect(updating.opensUpdateWindow(for: "0.1.1", automatic: true))

    // An idle window goes when its switch is turned off or the offer goes; a failed update keeps it.
    #expect(!updating.updateWindowStale)
    updatingUpdates.setShowsWindow(false)
    #expect(updating.updateWindowStale == false)
    let (idle, idleUpdates) = await offered()
    defer { idle.stop(); idleUpdates.stop() }
    #expect(!idle.updateWindowStale)
    idleUpdates.setShowsWindow(false)
    #expect(idle.updateWindowStale)
    idleUpdates.setShowsWindow(true)
    idleUpdates.suppress("0.1.1")
    #expect(idle.updateWindowStale)

    let (unfinished, unfinishedUpdates) = await offered(setupCompleted: false)
    defer { unfinished.stop(); unfinishedUpdates.stop() }
    #expect(!unfinished.opensUpdateWindow(for: "0.1.1", automatic: true))

    // A source checkout updates with its own tools, so its offer stays in the banner and the badge.
    let (attached, attachedUpdates) = await offered(mode: .attach)
    defer { attached.stop(); attachedUpdates.stop() }
    #expect(attached.updateOffered && !attached.opensUpdateWindow(for: "0.1.1", automatic: true))

    let (rolledBack, rolledBackUpdates) = await offered()
    defer { rolledBack.stop(); rolledBackUpdates.stop() }
    rolledBackUpdates.suppress("0.1.1")
    #expect(!rolledBack.opensUpdateWindow(for: "0.1.1", automatic: true))
}

@MainActor @Test func aRolledBackVersionIsNotOfferedAgainUntilAnExplicitCheckFindsIt() async throws {
    let defaults = preferences()
    let updates = LauncherUpdates(preferences: defaults, fetch: { release("0.1.1") }, authenticate: { _ in nil })
    updates.setAutomaticChecks(true)
    let back = UpdateNotice(id: UUID(), kind: .rolledBack, from: "0.1.0", to: "0.1.1")
    let model = LauncherModel(launcherVersion: "0.1.0", preferences: defaults, updates: updates, updateNotice: back)
    defer { model.stop(); updates.stop() }
    await updates.checkAndWait(automatic: true)
    #expect(updates.offered?.version == "0.1.1")
    #expect(model.updateNotice == back && !model.updateOffered && !model.updateAsks)
    model.dismissUpdateNotice()
    #expect(model.updateNotice == nil && !model.updateOffered && !model.updateAsks)

    await updates.checkManuallyAndWait()
    #expect(model.updateOffered && model.updateAsks)
    // An updated notice says nothing about other versions: a newer offer takes the banner at once,
    // with no need to dismiss the notice first.
    let fresh = LauncherUpdates(preferences: preferences(), fetch: { release("0.1.2") }, authenticate: { _ in nil })
    let updated = LauncherModel(launcherVersion: "0.1.1", preferences: preferences(), updates: fresh,
                                updateNotice: UpdateNotice(id: UUID(), kind: .updated, from: "0.1.0", to: "0.1.1"))
    defer { updated.stop(); fresh.stop() }
    #expect(updated.updateNotice != nil && !updated.updateAsks)
    await fresh.checkManuallyAndWait()
    #expect(updated.updateNotice != nil && updated.updateOffered && updated.updateAsks)
}

@MainActor @Test func aDismissedNoticeStaysDismissedOnTheNextOpenButANewerOneShows() async throws {
    let defaults = preferences()
    let notice = UpdateNotice(id: UUID(), kind: .updated, from: "0.1.0", to: "0.1.1")
    let first = LauncherModel(launcherVersion: "0.1.1", preferences: defaults, updateNotice: notice)
    #expect(first.updateNotice == notice)
    first.dismissUpdateNotice()
    first.stop()
    let reopened = LauncherModel(launcherVersion: "0.1.1", preferences: defaults, updateNotice: notice)
    #expect(reopened.updateNotice == nil)
    reopened.stop()
    let later = UpdateNotice(id: UUID(), kind: .updated, from: "0.1.1", to: "0.1.2")
    let next = LauncherModel(launcherVersion: "0.1.2", preferences: defaults, updateNotice: later)
    #expect(next.updateNotice == later)
    next.stop()
}

@MainActor @Test func onlyAnAppThatOwnsItsEngineGetsAnInstaller() async throws {
    let home = FileManager.default.temporaryDirectory.appendingPathComponent("panel-\(UUID().uuidString)")
    let operations = operations(home: home, handOffs: HandOffs())
    let owned = LauncherModel(mode: .owned(leftover: nil), installOperations: operations)
    let attached = LauncherModel(mode: .attach, installOperations: operations)
    #expect(owned.installer != nil && attached.installer == nil)
    owned.stop()
    attached.stop()
}

@MainActor @Test func updateIsTheOnlyPressEvenDuringAScanAndTheAboutDotStopsAskingOnceItStarts() async throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("panel-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: root) }
    let path = root.appendingPathComponent("installation.json")
    try Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58241","version":"0.1.0","format":1}"#.utf8).write(to: path)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: path.path)
    let engine = Engine()
    await engine.set(scanning: true)
    let handOffs = HandOffs()
    let updates = LauncherUpdates(preferences: preferences(), fetch: { release("0.1.1") }, authenticate: { _ in nil })
    let model = LauncherModel(registration: path, readStatus: { try await engine.read($0) }, launcherVersion: "0.1.0",
                              updates: updates, installOperations: operations(home: root, handOffs: handOffs))
    defer { model.stop(); updates.stop() }
    await model.refreshAndWait()
    await updates.checkManuallyAndWait()
    let installer = try #require(model.installer)
    #expect(model.verified?.scanAction == .stop && model.updateAsks)

    // The scan still runs: a verified update hands over at once, with no second press.
    await installer.installAndWait("0.1.1")
    #expect(handOffs.plans.count == 1 && installer.activity == .restarting && !model.updateAsks)
    #expect(model.verified?.scanAction == .stop)
}

@Test func theStepsAfterTheDownloadNameThemselvesInEveryLanguage() {
    let english = LauncherCopy(language: "en")
    #expect(UpdateStep.title(.downloading(received: 1, total: 2), version: "0.1.8", copy: english) == "Downloading 0.1.8")
    #expect(UpdateStep.title(.verifying, version: "0.1.8", copy: english) == "Checking 0.1.8")
    #expect(UpdateStep.title(.restarting, version: "0.1.8", copy: english) == "Restarting to update")
    for language in ["en", "es", "zh-Hans"] {
        let copy = LauncherCopy(language: language)
        let titles = [UpdateActivity.downloading(received: 1, total: 2), .verifying, .restarting]
            .map { UpdateStep.title($0, version: "0.1.8", copy: copy) }
        #expect(Set(titles).count == 3, "\(language): \(titles)")
        #expect(!titles.contains(copy.text("reason-other")), "\(language) is missing a step's message")
    }
}

@Test func downloadMegabytesExistOnlyOnceTheSizeIsKnownAndOnlyForTheDownload() {
    let english = LauncherCopy(language: "en")
    #expect(UpdateSize.progress(received: 80_812_000, total: 181_061_003, copy: english) == "81 of 181 MB")
    #expect(UpdateSize.progress(received: 0, total: 0, copy: english) == nil)
    // The steps after the download draw a full line from 1 of 1, which is not a size.
    #expect(UpdateSize.progress(received: 1, total: 1, copy: english) == nil)
}

@Test func downloadProgressReadsInWholeMegabytesWithTheUnitOnce() {
    let english = Locale(identifier: "en_US")
    #expect(UpdateSize.megabytes(30_812_000, unit: false, locale: english) == "31")
    #expect(UpdateSize.megabytes(181_061_003, unit: true, locale: english) == "181 MB")
    #expect(UpdateSize.megabytes(0, unit: false, locale: english) == "0")
    #expect(UpdateSize.megabytes(400_000, unit: false, locale: english) == "0")
}

@Test func updateSizesAreWrittenTheWayTheAppsLanguageWritesNumbers() {
    let spanish = LauncherCopy(language: "es", regional: Locale(identifier: "es_ES"))
    #expect(UpdateSize.bytes(5_600_000_000, locale: spanish.locale) == "5,6 GB")
    #expect(UpdateSize.progress(received: 12_345_000_000, total: 23_456_000_000, copy: spanish) == "12.345 de 23.456 MB")
    let english = LauncherCopy(language: "en", regional: Locale(identifier: "en_US"))
    #expect(UpdateSize.bytes(5_600_000_000, locale: english.locale) == "5.6 GB")
    #expect(UpdateSize.progress(received: 12_345_000_000, total: 23_456_000_000, copy: english) == "12,345 of 23,456 MB")
}

/// A control that cannot be pressed must not look like one that can: What's new while the engine
/// is down, Check now while checking, setup Back while busy.
@MainActor @Test func everyButtonStyleLooksDifferentWhenItCannotBePressed() throws {
    func pixels(_ button: some View) throws -> Data {
        let host = NSHostingView(rootView: button.padding(6).background(Color.white).environment(\.colorScheme, .light))
        host.frame = NSRect(origin: .zero, size: host.fittingSize)
        host.layoutSubtreeIfNeeded()
        let bitmap = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: bitmap)
        return try #require(bitmap.representation(using: .png, properties: [:]))
    }
    let palette = LaunchPalette(dark: false)
    let styles: [(String, (Bool) -> AnyView)] = [
        ("quiet", { AnyView(Button("Scan now") {}.buttonStyle(QuietButtonStyle()).frame(width: 120).disabled($0)) }),
        ("footer", { AnyView(Button("Settings") {}.buttonStyle(FooterButtonStyle()).disabled($0)) }),
        ("mini", { AnyView(Button("Check now") {}.buttonStyle(MiniButtonStyle()).disabled($0)) }),
        ("pill", { AnyView(Button("Update") {}.buttonStyle(PillButtonStyle()).disabled($0)) }),
        ("link", { AnyView(Button("What's new") {}.buttonStyle(RoleBandLauncher.LinkButtonStyle()).disabled($0)) }),
        ("launch", { AnyView(Button("Back") {}.buttonStyle(LaunchButtonStyle(palette: palette)).disabled($0)) }),
        ("launch primary", { AnyView(Button("Continue") {}.buttonStyle(LaunchButtonStyle(palette: palette, primary: true)).disabled($0)) }),
    ]
    for (name, button) in styles {
        #expect(try pixels(button(false)) != pixels(button(true)), "\(name) looks the same when disabled")
    }
}

/// Setup, notes, the status window and the blocked window all close with Command-W, minimize with
/// Command-M, and let the person copy selected diagnostics or notes.
@MainActor @Test func everyWindowClosesMinimizesAndCopiesFromTheKeyboardInEveryLanguage() throws {
    let expected: [(shortcut: String, action: Selector, key: String)] = [
        ("w", #selector(NSWindow.performClose(_:)), "menu-close"), ("m", #selector(NSWindow.performMiniaturize(_:)), "menu-minimize"),
        ("c", #selector(NSText.copy(_:)), "menu-copy"), ("a", #selector(NSText.selectAll(_:)), "menu-select-all"),
        ("q", #selector(NSApplication.terminate(_:)), "quit"),
    ]
    for language in ["en", "es", "zh-Hans"] {
        let copy = LauncherCopy(language: language)
        let items = AppMenu.make(copy).items.flatMap { $0.submenu?.items ?? [] }
        for (shortcut, action, key) in expected {
            let item = try #require(items.first { $0.keyEquivalent == shortcut && $0.keyEquivalentModifierMask == .command },
                                    "\(language) has no Command-\(shortcut.uppercased())")
            #expect(item.action == action && item.title == copy.text(key) && item.title != key)
        }
    }
}

@MainActor @Test func theSwitchJumpsInsteadOfSlidingUnderReduceMotion() {
    #expect(InkSwitchStyle.animation(reduceMotion: true) == nil)
    #expect(InkSwitchStyle.animation(reduceMotion: false) != nil)
}

@MainActor @Test func theBrowserRowsOpenPagesNoOtherRowAlreadyOpens() {
    // All settings lands on the settings page's first tab, Companies, so no row may open that tab.
    #expect(SettingsTab.browserLinks.map(\.route) == [.schedule, .settings])
    #expect(SettingsTab.browserLinks.map(\.title) == ["panel-scan-times", "panel-all-settings"])
}

@MainActor @Test func theAboutTabLeadsToThePublicProjectAndItsFeedbackFormsInEveryLanguage() {
    #expect(AboutTab.projectLinks.map(\.url.absoluteString) == [
        "https://github.com/roleband/roleband", "https://github.com/roleband/roleband/issues/new/choose",
    ])
    // Only the star row is GitHub's; the feedback row keeps a system symbol.
    #expect(AboutTab.projectLinks.map(\.github) == [true, false])
    for language in ["en", "es", "zh-Hans"] {
        let copy = LauncherCopy(language: language)
        for key in ["panel-open-source"] + AboutTab.projectLinks.flatMap({ [$0.title, $0.caption] }) {
            #expect(copy.text(key) != key, "\(language) has no \(key)")
        }
    }
    for link in AboutTab.projectLinks {
        #expect(NSImage(systemSymbolName: link.symbol, accessibilityDescription: nil) != nil, "\(link.symbol) is not a symbol")
    }
}

@Test func theGitHubMarkIsTheCatCutOutOfAFilledCircleCentredInItsFrame() {
    let mark = GitHubMark().path(in: CGRect(x: 0, y: 0, width: 40, height: 32))
    // A wide frame draws the mark at its height, centred: 32 wide starting 4 points in. Its bottom
    // stops just short of the frame, where the circle opens between the cat's legs.
    let bounds = mark.boundingRect
    #expect(abs(bounds.minX - 4) < 0.1 && abs(bounds.width - 32) < 0.1 && abs(bounds.minY) < 0.1)
    #expect(bounds.maxY > 31 && bounds.maxY <= 32)
    // The ring around the cat is ink; the cat's face, its chest and the gap under its tail are not.
    for filled in [CGPoint(x: 6, y: 16), CGPoint(x: 34, y: 16), CGPoint(x: 20, y: 2)] {
        #expect(mark.contains(filled), "\(filled) should be filled")
    }
    for clear in [CGPoint(x: 20, y: 14), CGPoint(x: 20, y: 24), CGPoint(x: -1, y: 16), CGPoint(x: 39, y: 30)] {
        #expect(!mark.contains(clear), "\(clear) should be clear")
    }
}

@Test func scheduledScanningSwitchedOffByTheEngineOffersNoLinkThatCannotTurnItOn() throws {
    let now = Date(timeIntervalSince1970: 1_793_520_000)
    let picture = try JSONDecoder().decode(ScanPicture.self, from: Data(
        #"{"in_flight":[],"last_stopped":false,"next_scan_at":"2026-10-31T15:00:00Z"}"#.utf8))
    let off = ScheduleLine.of(phase: .idle, schedule: ScheduleState(enabled: false, pausable: false, pausedUntil: nil),
                              picture: picture, now: now)
    #expect(off == .off)
    #expect(off.scheduleLink == nil)
    let on = ScheduleLine.of(phase: .idle, schedule: ScheduleState(enabled: true, pausable: true, pausedUntil: nil),
                             picture: picture, now: now)
    #expect(on.scheduleLink == "scan-edit-schedule")
    #expect(ScheduleLine.of(phase: .stopping, schedule: nil, picture: picture, now: now).scheduleLink == nil)
}

@Test func aReadFirstOfferOpensItsNotesInsteadOfInstalling() throws {
    func offer(_ notes: String) throws -> OfferedRelease {
        try OfferedRelease.decode(JSONSerialization.data(withJSONObject: [
            "tag_name": "v0.2.0", "html_url": "https://github.com/roleband/roleband/releases/tag/v0.2.0", "body": notes,
            "draft": false, "prerelease": false]), from: .production)
    }
    // Only a signed notice makes a release read-first; the same words as a heading in the notes do not.
    #expect(OfferButton.of(try offer("## Added\n- More.").signed(notice: "A backup is made first.")) == .readFirst)
    #expect(OfferButton.of(try offer("## Before you update\nA backup is made first.\n\n## Added\n- More.")) == .install)
    #expect(OfferButton.of(try offer("## Added\n- More.")) == .install)
    #expect(OfferButton.of(nil) == .install)
}

/// The header shows him on every tab, so the app's icon in one of them would be him twice.
@MainActor @Test func noTabOfThePanelShowsTheAppIconUnderTheLight() throws {
    let app = NSApplication.shared, icon = app.applicationIconImage
    defer { app.applicationIconImage = icon }
    app.applicationIconImage = NSImage(size: NSSize(width: 64, height: 64), flipped: false) { rect in
        NSColor(deviceRed: 1, green: 0, blue: 1, alpha: 1).setFill()
        rect.fill()
        return true
    }
    func showsTheIcon(_ view: some View, _ size: NSSize) throws -> Bool {
        let host = NSHostingView(rootView: view.environment(\.colorScheme, .light).frame(width: size.width, height: size.height, alignment: .top))
        host.frame = NSRect(origin: .zero, size: size)
        host.layoutSubtreeIfNeeded()
        let bitmap = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: bitmap)
        for x in stride(from: 0, to: bitmap.pixelsWide, by: 6) {
            for y in stride(from: 0, to: bitmap.pixelsHigh, by: 6) {
                if let seen = bitmap.colorAt(x: x, y: y)?.usingColorSpace(.deviceRGB), seen.alphaComponent > 0.9,
                   seen.redComponent > 0.8, seen.blueComponent > 0.8, seen.greenComponent < 0.35 { return true }
            }
        }
        return false
    }
    #expect(try showsTheIcon(Image(nsImage: app.applicationIconImage).resizable(), NSSize(width: 38, height: 38)), "the probe finds the icon")
    let updates = LauncherUpdates(preferences: preferences(), fetch: { release("0.1.0") }, authenticate: { _ in nil })
    let model = LauncherModel(registration: FileManager.default.temporaryDirectory.appendingPathComponent("none-\(UUID().uuidString)"),
                              launcherVersion: "0.1.0", updates: updates)
    defer { model.stop(); updates.stop() }
    for tab in PanelTab.allCases {
        model.panelTab = tab
        #expect(try !showsTheIcon(MainPanel(model: model, notes: {}, offered: {}), NSSize(width: PanelMetrics.width, height: 700)), "\(tab)")
    }
}

@MainActor @Test func anOfferedUpdateMarksTheMenuBarIconAtRestAndItsLabelNamesTheVersion() async throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("panel-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: root) }
    let path = root.appendingPathComponent("installation.json")
    try Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58241","version":"0.1.0","format":1}"#.utf8).write(to: path)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: path.path)
    let engine = Engine()
    let updates = LauncherUpdates(preferences: preferences(), fetch: { release("0.1.1") }, authenticate: { _ in nil })
    let model = LauncherModel(registration: path, readStatus: { try await engine.read($0) }, launcherVersion: "0.1.0", updates: updates)
    defer { model.stop(); updates.stop() }
    await model.refreshAndWait()
    let state = "RoleBand: " + model.text(model.titleKey, model.helpValues)
    #expect(model.symbol == "checkmark.circle" && model.light == .calm && !model.updateOffered && model.menuBarTitle == state)

    await updates.checkManuallyAndWait()
    #expect(model.light == .calm && model.updateOffered)
    #expect(model.menuBarTitle == state + ". Version 0.1.1 is ready")

    // A running scan has its own mark, which carries no arrow; the arrow is back when it ends.
    await engine.set(scanning: true)
    await model.refreshAndWait()
    #expect(model.light == .looking)
    await engine.set(scanning: false)
    await model.refreshAndWait()
    #expect(model.light == .calm && model.updateOffered)

    // A version that was rolled back is not offered, so it marks nothing.
    updates.suppress("0.1.1")
    #expect(model.light == .calm && !model.updateOffered && model.menuBarTitle == state)
}

/// The icon's state reaches VoiceOver and never a tooltip, which macOS can leave on the desktop
/// while a scan changes the state under a collapsed menu bar.
@MainActor @Test func theMenuBarIconSpeaksItsStateWithoutATooltip() {
    let button = NSButton(), icon = MenuBarIcon(reduceMotion: { true })
    button.toolTip = "RoleBand: Ready"
    for label in ["RoleBand: Scanning…", "RoleBand: Adding the last roles", "RoleBand: Ready. Version 0.1.1 is ready"] {
        icon.show(.looking, updateOffered: false, label: label, on: button)
        #expect(button.accessibilityLabel() == label)
        #expect(button.toolTip == nil)
        #expect(button.image === BrandGlyph.menuBar(.looking))
    }
}

/// The step bar is one stop for VoiceOver: it says where the person is and how many steps there
/// are, and names only the current step, not all four in a row.
@MainActor @Test func theSetupStepBarSaysWhichStepOfHowMany() {
    let english = LauncherCopy(language: "en")
    #expect(SetupView.steps.map { SetupView.progressLabel($0, copy: english) } == [
        "Step 1 of 4: Welcome", "Step 2 of 4: Get ready", "Step 3 of 4: At login", "Step 4 of 4: Ready",
    ])
    // Installation runs inside the first bar and reads as it.
    #expect(SetupView.progressLabel(.installation, copy: english) == "Step 1 of 4: Welcome")
    #expect(SetupView.progressLabel(.login, copy: LauncherCopy(language: "es")) == "Paso 3 de 4: Al iniciar sesión")
    #expect(SetupView.progressLabel(.login, copy: LauncherCopy(language: "zh-Hans")) == "第 3 步，共 4 步：登录时")
}
