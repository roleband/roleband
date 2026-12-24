import Foundation
import Testing
@testable import LauncherCore

// The engine writes alerts in the format of launcher/windows/contracts/engine-alerts.json
// (backend/tests/test_osnotify.py); these hold the Mac app's side of it.
private struct AlertFolder {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("roleband-alerts-\(UUID().uuidString)")
    var url: URL { EngineAlerts.folder(root) }
    let contract: [String: Any]
    let now = Date(timeIntervalSince1970: 1_767_259_800) // 2026-01-01T09:30:00Z

    init() throws {
        let shared = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../windows/contracts/engine-alerts.json").standardizedFileURL
        let data = try Data(contentsOf: shared)
        contract = try JSONSerialization.jsonObject(with: data) as! [String: Any]
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
    }
    func remove() { try? FileManager.default.removeItem(at: root) }
    func leave(_ name: String, _ change: [String: Any] = [:]) throws {
        let record = (contract["example"] as! [String: Any]).merging(change) { $1 }
        try JSONSerialization.data(withJSONObject: record).write(to: url.appendingPathComponent(name))
    }
    func files() throws -> [String] { try FileManager.default.contentsOfDirectory(atPath: url.path).sorted() }
}

@Test func theEngineIsToldTheFolderTheAppReads() throws {
    let folder = try AlertFolder()
    defer { folder.remove() }
    #expect(folder.contract["environment"] as? String == EngineAlerts.variable)
    #expect(folder.contract["folder"] as? String == folder.url.lastPathComponent)
    #expect(folder.contract["format"] as? Int == EngineAlerts.format)
    #expect(folder.contract["max_bytes"] as? Int == EngineAlerts.maxBytes)

    let home = folder.root.appendingPathComponent("home")
    let configuration = try HostConfiguration(resources: folder.root.appendingPathComponent("RoleBand.app/Contents/Resources"), home: home,
        installation: JSONDecoder().decode(Installation.self, from: Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58329","version":"0.1.0","format":1}"#.utf8)))
    #expect(configuration.environment(token: "t")[EngineAlerts.variable] == EngineAlerts.folder(HomeLayout(home).data).path)
}

@Test func theContractsExampleIsTakenOnceAndItsFileIsGone() throws {
    let folder = try AlertFolder()
    defer { folder.remove() }
    let example = folder.contract["example"] as! [String: Any]
    try folder.leave("00000000000000000001-10.json")

    let taken = EngineAlerts.take(folder.url, now: folder.now)

    #expect(taken.count == 1)
    #expect(taken.first?.title == example["title"] as? String)
    #expect(taken.first?.message == example["message"] as? String)
    #expect(taken.first?.subtitle == nil && taken.first?.opens == nil)
    #expect(try folder.files().isEmpty)
    #expect(EngineAlerts.take(folder.url, now: folder.now).isEmpty)
}

@Test func alertsComeInTheOrderTheyWereWrittenAndABurstShowsTheFirstThree() throws {
    let folder = try AlertFolder()
    defer { folder.remove() }
    for (name, message) in [("4", "fourth"), ("2", "second"), ("1", "first"), ("3", "third")] {
        try folder.leave("0000000000000000000\(name)-7.json", ["message": message])
    }
    #expect(EngineAlerts.take(folder.url, now: folder.now).map(\.message) == ["first", "second", "third"])
    #expect(try folder.files().isEmpty)
}

@Test func whatIsNotAnAlertIsDeletedUnshownAndAFileStillBeingWrittenWaits() throws {
    let folder = try AlertFolder()
    defer { folder.remove() }
    try folder.leave("01.json", ["format": 2])
    try folder.leave("02.json", ["message": " "])
    try folder.leave("03.json", ["created_at": "2026-01-01T08:29:00+00:00"])
    try folder.leave("04.json", ["message": String(repeating: "x", count: EngineAlerts.maxBytes)])
    try Data("not json".utf8).write(to: folder.url.appendingPathComponent("05.json"))
    try folder.leave(".06.json.tmp")
    // A folder named like an alert is left alone with what it holds.
    let kept = folder.url.appendingPathComponent("07.json")
    try FileManager.default.createDirectory(at: kept, withIntermediateDirectories: false)
    try Data("kept".utf8).write(to: kept.appendingPathComponent("inside"))

    #expect(EngineAlerts.take(folder.url, now: folder.now).isEmpty)
    #expect(try folder.files() == [".06.json.tmp", "07.json"])
    #expect(FileManager.default.fileExists(atPath: kept.appendingPathComponent("inside").path))
}

@Test func anAlertOpensOnlyAPageOfTheDashboard() throws {
    let folder = try AlertFolder()
    defer { folder.remove() }
    let installation = try JSONDecoder().decode(Installation.self, from: Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:58329","version":"0.1.0","format":1}"#.utf8))
    try folder.leave("1.json", ["opens": "/job/12"])
    let opens = try #require(EngineAlerts.take(folder.url, now: folder.now).first?.opens)
    #expect(try BrowserRoute.page(opens).url(for: installation).absoluteString == "http://127.0.0.1:58329/job/12")

    for path in ["https://example.com/", "//example.com/job/1", "job/1", "/job/1?next=x", "/../x", "/job/%2e", "/a\\b", ""] {
        #expect(!BrowserRoute.isPage(path), "\(path)")
        try folder.leave("2.json", ["opens": path])
        let alert = try #require(EngineAlerts.take(folder.url, now: folder.now).first)
        #expect(alert.opens == nil, "the news still shows; its click opens the app")
        #expect(throws: (any Error).self) { try BrowserRoute.page(path).url(for: installation) }
    }
}
