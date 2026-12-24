import Combine
import Foundation
import LauncherCore
import Testing
import UserNotifications
@testable import RoleBandLauncher

/// macOS's side: its permission, its question, and what it was given to show.
@MainActor
private final class Center {
    var permission: NotificationPermission
    var questions = 0
    var shown: [EngineAlert] = []
    /// While set, the question stays on screen until `answer`.
    var holds = false
    /// Runs while macOS's permission is being read.
    var whileReading: () -> Void = {}
    private var waiting: [CheckedContinuation<Bool, Never>] = []
    init(_ permission: NotificationPermission) { self.permission = permission }
    var service: NotificationService {
        NotificationService(permission: { self.whileReading(); return self.permission }, request: {
            self.questions += 1
            if self.holds { return await withCheckedContinuation { self.waiting.append($0) } }
            self.permission = .allowed
            return true
        }, post: { self.shown.append($0) }, openSettings: {})
    }
    func answer(_ allowed: Bool) {
        permission = allowed ? .allowed : .refused
        waiting.forEach { $0.resume(returning: allowed) }
        waiting = []
    }
}

@MainActor private func until(_ met: () -> Bool) async throws {
    // Ends as soon as `met` holds: a busy Mac can take many seconds to run the main actor's other work.
    let deadline = ContinuousClock.now + .seconds(60)
    while !met(), ContinuousClock.now < deadline { try await Task.sleep(for: .milliseconds(5)) }
    #expect(met())
}

private func alert(_ message: String, opens: String? = nil, age: TimeInterval = 0) -> EngineAlert {
    EngineAlert(title: "New top pick", message: message, opens: opens, createdAt: Date().addingTimeInterval(-age))
}

private func installation() throws -> Installation {
    try JSONDecoder().decode(Installation.self, from: Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58251","version":"0.1.0","format":1}"#.utf8))
}

private func reply(_ install: Installation, topPicksOn: Bool? = nil, hold: [String: String]? = nil) throws -> VerifiedStatus {
    var status: [String: Any] = ["observed_at": "2026-10-27T18:00:00Z", "activity": "idle", "attention": [], "model": "ready"]
    if let hold { status["hold"] = hold }
    var identity = try JSONSerialization.jsonObject(with: JSONEncoder().encode(install)) as! [String: Any]
    identity["status"] = status
    if let topPicksOn { identity["top_picks_on"] = topPicksOn }
    return try StatusClient.decode(JSONSerialization.data(withJSONObject: ["db": "ok", "launcher": identity]), status: 200, installation: install)
}

private func leaveAlert(in home: URL, _ message: String) throws {
    let folder = EngineAlerts.folder(HomeLayout(home).data)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let record: [String: Any] = ["format": 1, "title": "New top pick", "message": message, "subtitle": NSNull(), "opens": "/job/7",
                                 "created_at": ISO8601DateFormatter().string(from: Date())]
    try JSONSerialization.data(withJSONObject: record).write(to: folder.appendingPathComponent("\(UUID().uuidString).json"))
}

private func scratchHome() -> URL {
    FileManager.default.temporaryDirectory.appendingPathComponent("notification-home-\(UUID().uuidString)")
}

@MainActor
@Test func theFirstAlertAsksMacOSOnceAndWaitsForItsAnswer() async throws {
    let center = Center(.undecided)
    center.holds = true
    let notifications = LauncherNotifications(preferences: .scratch("notifications"), service: center.service)
    let first = Task { await notifications.deliver { [alert("first")] } }
    let second = Task { await notifications.deliver { [alert("second")] } }
    try await until { center.questions == 1 }
    #expect(center.shown.isEmpty)
    #expect(notifications.waiting, "the person is told that macOS waits for them")
    center.answer(true)
    await first.value
    await second.value
    #expect(!notifications.waiting)
    #expect(center.questions == 1, "two alerts share one question")
    #expect(Set(center.shown.map(\.message)) == ["first", "second"])
}

@MainActor
@Test func anAnswerAnHourLaterDoesNotBringBackOldNews() async throws {
    let center = Center(.undecided)
    let notifications = LauncherNotifications(preferences: .scratch("notifications"), service: center.service,
                                              now: { Date().addingTimeInterval(3700) })
    await notifications.deliver { [alert("old")] }
    #expect(center.questions == 1 && center.shown.isEmpty)
}

@MainActor
@Test func aRefusalShowsNothingIsNamedAndIsNeverAskedAgainUntilSystemSettingsAllowIt() async throws {
    let center = Center(.undecided)
    center.holds = true
    let notifications = LauncherNotifications(preferences: .scratch("notifications"), service: center.service)
    let delivery = Task { await notifications.deliver { [alert("one")] } }
    try await until { center.questions == 1 }
    center.answer(false)
    await delivery.value
    await notifications.deliver { [alert("two")] }
    #expect(center.questions == 1 && center.shown.isEmpty && notifications.refused && !notifications.waiting)

    center.permission = .allowed
    await notifications.refresh()
    #expect(!notifications.refused)
    await notifications.deliver { [alert("three")] }
    #expect(center.shown.map(\.message) == ["three"])
}

@MainActor
@Test func onlyAnUnansweredQuestionIsNamedAsWaitingAndSystemSettingsCanAnswerIt() async throws {
    for answered in [NotificationPermission.allowed, .refused] {
        let settled = Center(answered)
        let notifications = LauncherNotifications(preferences: .scratch("notifications"), service: settled.service)
        var everWaited = false
        let watch = notifications.$waiting.sink { everWaited = everWaited || $0 }
        await notifications.ask()
        #expect(!everWaited && settled.questions == 0)
        watch.cancel()

        let center = Center(.undecided)
        center.holds = true
        let asked = LauncherNotifications(preferences: .scratch("notifications"), service: center.service)
        let question = Task { await asked.ask() }
        try await until { asked.waiting }
        await asked.refresh()
        #expect(asked.waiting, "opening the panel does not answer the question")
        center.permission = answered
        await asked.refresh()
        #expect(!asked.waiting && asked.refused == (answered == .refused))
        center.answer(answered == .allowed)
        _ = await question.value
    }
}

@MainActor
@Test func turningTheSwitchOffWhileThePermissionIsReadStopsTheQuestion() async throws {
    let center = Center(.undecided)
    let notifications = LauncherNotifications(preferences: .scratch("notifications"), service: center.service)
    center.whileReading = { notifications.choose(false) }
    #expect(await notifications.ask() == false)
    #expect(center.questions == 0 && !notifications.waiting)
}

@MainActor
@Test func anAlertStaysInItsFileUntilMacOSIsAnsweredSoTheNextOpenStillHasIt() async throws {
    let home = scratchHome()
    defer { try? FileManager.default.removeItem(at: home) }
    let folder = EngineAlerts.folder(HomeLayout(home).data)
    let host = OwnedEngineService(start: {}, restart: {}, stop: {}, snapshot: { OwnedEngineSnapshot(state: .running) })
    func open(_ center: Center) -> LauncherModel {
        let preferences = UserDefaults.scratch("notifications")
        preferences.set(true, forKey: "setupCompleted")
        return LauncherModel(ownedEngine: host, preferences: preferences, notificationService: center.service, homeURL: home)
    }
    let unanswered = Center(.undecided)
    unanswered.holds = true
    let first = open(unanswered)
    try leaveAlert(in: home, "Staff Engineer at Acme")
    await first.refreshHost()
    try await until { unanswered.questions == 1 }
    await first.refreshHost()
    #expect(EngineAlerts.waiting(folder) && unanswered.shown.isEmpty)
    // The app quits with the question up: the alert is not taken by an answer that comes with it.
    #expect(await first.shutdown())
    unanswered.answer(true)
    try await Task.sleep(for: .milliseconds(50))
    #expect(EngineAlerts.waiting(folder) && unanswered.shown.isEmpty)

    let answered = Center(.allowed)
    let next = open(answered)
    defer { next.stop() }
    await next.refreshHost()
    try await until { answered.shown.count == 1 }
    #expect(answered.shown.map(\.message) == ["Staff Engineer at Acme"] && !EngineAlerts.waiting(folder))

    // A refusal takes what waits, so allowing notifications later brings no old news back.
    let refusing = Center(.refused)
    let last = open(refusing)
    defer { last.stop() }
    try leaveAlert(in: home, "Designer at Acme")
    await last.refreshHost()
    try await until { !EngineAlerts.waiting(folder) }
    #expect(refusing.shown.isEmpty)
}

@MainActor
@Test func aRequestMacOSTurnsDownWithoutAskingLeavesNothingToWaitFor() async throws {
    // macOS does this to an app it has not registered: no question, and the permission stays undecided.
    var service = Center(.undecided).service
    service.permission = { .undecided }
    service.request = { false }
    let notifications = LauncherNotifications(preferences: .scratch("notifications"), service: service)
    #expect(await notifications.ask() == false)
    #expect(!notifications.waiting && !notifications.refused)
}

@MainActor
@Test func theSwitchOffShowsNothingAsksNothingAndStaysOffAtTheNextOpen() async throws {
    let center = Center(.undecided)
    let preferences = UserDefaults.scratch("notifications")
    let notifications = LauncherNotifications(preferences: preferences, service: center.service)
    #expect(notifications.isOn)
    notifications.set(false)
    await notifications.deliver { [alert("one")] }
    notifications.picksAreOn()
    let reopened = LauncherNotifications(preferences: preferences, service: center.service)
    #expect(!reopened.isOn)
    await reopened.deliver { [alert("two")] }
    #expect(center.questions == 0 && center.shown.isEmpty)
    reopened.set(true)
    try await until { center.questions == 1 }
}

@MainActor
@Test func setupAsksMacOSWhenThePersonContinuesPastTheSwitchAndDoesNotWaitForTheAnswer() async throws {
    for on in [true, false] {
        let center = Center(.undecided)
        center.holds = true
        let model = LauncherModel(notificationService: center.service)
        defer { model.stop() }
        model.step = .login
        model.notifications.choose(on)
        #expect(center.questions == 0, "the switch alone asks nothing")
        // The question is still on screen when this returns.
        await model.advanceSetup()
        #expect(model.step == .done)
        if on { try await until { center.questions == 1 } }
        else { try await Task.sleep(for: .milliseconds(50)); #expect(center.questions == 0) }
        #expect(model.notifications.waiting == on, "Ready says that macOS waits only when it was asked")
        center.answer(true)
    }
}

@MainActor
@Test func topPicksBeingOnAsksAPersonWhoseSetupNeverDid() async throws {
    let install = try installation()
    for (picks, completed, expected) in [(true, true, 1), (false, true, 0), (nil, true, 0), (true, false, 0)] as [(Bool?, Bool, Int)] {
        let center = Center(.undecided)
        let preferences = UserDefaults.scratch("notifications")
        preferences.set(completed, forKey: "setupCompleted")
        let model = LauncherModel(installation: .fixed(install), readStatus: { try reply($0, topPicksOn: picks) },
                                  preferences: preferences, notificationService: center.service)
        defer { model.stop() }
        await model.refreshAndWait()
        await model.refreshAndWait()
        #expect(model.verified != nil)
        if expected == 1 { try await until { center.questions == 1 } } else { try await Task.sleep(for: .milliseconds(50)) }
        #expect(center.questions == expected, "picks \(String(describing: picks)), setup done \(completed)")
    }
}

@MainActor
@Test func theModelShowsWhatTheEngineLeftOnceSetupIsDone() async throws {
    for completed in [true, false] {
        let home = scratchHome()
        defer { try? FileManager.default.removeItem(at: home) }
        let center = Center(.allowed)
        let preferences = UserDefaults.scratch("notifications")
        preferences.set(completed, forKey: "setupCompleted")
        // The engine is down, which is one of the things an alert reports.
        let host = OwnedEngineService(start: {}, restart: {}, stop: {}, snapshot: { OwnedEngineSnapshot(state: .needsAttention) })
        let model = LauncherModel(ownedEngine: host, preferences: preferences, notificationService: center.service, homeURL: home)
        defer { model.stop() }
        try leaveAlert(in: home, "Staff Engineer at Acme")
        await model.refreshHost()
        if completed { try await until { center.shown.count == 1 } } else { try await Task.sleep(for: .milliseconds(50)) }
        #expect(center.shown.map(\.message) == (completed ? ["Staff Engineer at Acme"] : []))
        #expect(center.shown.allSatisfy { $0.opens == "/job/7" })
        #expect(try FileManager.default.contentsOfDirectory(atPath: EngineAlerts.folder(HomeLayout(home).data).path).isEmpty)
    }
}

@MainActor
@Test func aClickedPickOpensItsRoleEvenWhenThePanelHasSomethingToSay() async throws {
    let install = try installation()
    var opened: [String] = []
    var panels = 0
    let model = LauncherModel(installation: .fixed(install), readStatus: { try reply($0, hold: ["kind": "attention", "reason": "schema_pending"]) },
                              openBrowser: { opened.append($0.absoluteString); return true })
    defer { model.stop() }
    model.openClicked(.page("/job/7"), otherwise: { panels += 1 })
    try await until { !opened.isEmpty }
    #expect(opened == ["http://127.0.0.1:58251/job/7"] && panels == 0)
}

@MainActor
@Test func aClickWhileTheEngineStartsShowsThePanelAndOpensTheRoleOnceItRuns() async throws {
    let install = try installation()
    let engine = StartingEngine()
    let host = OwnedEngineService(start: {}, restart: {}, stop: {}, snapshot: { await engine.snapshot })
    var opened: [String] = []
    var panels = 0
    let model = LauncherModel(installation: .fixed(install), ownedEngine: host, readStatus: { try reply($0) },
                              openBrowser: { opened.append($0.absoluteString); return true })
    defer { model.stop() }
    await model.refreshHost()
    model.openClicked(.page("/job/7"), otherwise: { panels += 1 })
    #expect(panels == 1 && opened.isEmpty)
    await engine.set(.running)
    await model.refreshHost()
    try await until { !opened.isEmpty }
    #expect(opened == ["http://127.0.0.1:58251/job/7"])

    // An engine that stops for good drops the click: a page must not open long after it.
    await engine.set(.starting)
    await model.refreshHost()
    model.openClicked(.page("/job/8"), otherwise: { panels += 1 })
    await engine.set(.needsAttention)
    await model.refreshHost()
    await engine.set(.running)
    await model.refreshHost()
    await model.refreshAndWait()
    #expect(opened.count == 1)
}

private actor StartingEngine {
    var snapshot = OwnedEngineSnapshot(state: .starting)
    func set(_ state: HostState) { snapshot = OwnedEngineSnapshot(state: state) }
}

@MainActor
@Test func oneClickOpensOneThingWhicheverWayMacOSReportsIt() async throws {
    var events: [String] = []
    let reopenFirst = ReopenGate(wait: .milliseconds(80))
    reopenFirst.reopened { events.append("app") }
    reopenFirst.clicked { events.append("role") }
    try await Task.sleep(for: .milliseconds(200))
    #expect(events == ["role"])

    events = []
    let clickFirst = ReopenGate(wait: .milliseconds(1))
    clickFirst.clicked { events.append("role") }
    clickFirst.reopened { events.append("app") }
    try await Task.sleep(for: .milliseconds(100))
    #expect(events == ["role"])

    // Opening the app right after a click is not that click's report, whichever came first.
    for reopenLeads in [true, false] {
        events = []
        let gate = ReopenGate(wait: .milliseconds(20))
        if reopenLeads { gate.reopened { events.append("duplicate") } }
        gate.clicked { events.append("role") }
        if !reopenLeads { gate.reopened { events.append("duplicate") } }
        gate.reopened { events.append("app") }
        try await until { events.count == 2 }
        try await Task.sleep(for: .milliseconds(60))
        #expect(events == ["role", "app"], "reopen first: \(reopenLeads)")
    }

    events = []
    let alone = ReopenGate(wait: .milliseconds(1))
    alone.reopened { events.append("app") }
    try await until { events == ["app"] }
}

@Test func theNotificationCarriesItsWordsAndItsPageAndTheSameNewsReplacesItself() throws {
    let pick = NativeNotifications.request(for: alert("Staff Engineer at Acme", opens: "/job/7"))
    #expect(pick.content.title == "New top pick" && pick.content.body == "Staff Engineer at Acme")
    #expect(NativeNotifications.opens(pick.content) == "/job/7")
    #expect(pick.identifier == NativeNotifications.request(for: alert("Staff Engineer at Acme", opens: "/job/7", age: 60)).identifier)
    #expect(pick.identifier != NativeNotifications.request(for: alert("Staff Engineer at Acme", opens: "/job/8")).identifier)
    #expect(NativeNotifications.opens(NativeNotifications.request(for: alert("The scan failed.")).content) == nil)
    let forged = UNMutableNotificationContent()
    forged.userInfo = ["opens": "https://example.com"]
    #expect(NativeNotifications.opens(forged) == nil)
}
