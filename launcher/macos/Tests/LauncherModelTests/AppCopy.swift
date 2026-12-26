import AppKit
import Testing

/// A copy of this test process that runs one test as an app runs, in AppKit's event loop: a quit
/// waits there, and a window's timeline is played from there. Once a process has waited there
/// AppKit stops its main run loop whenever the window server sends it an event. An app's event loop
/// carries on. A test process has only the Swift runtime's bare run loop, which returns, and the
/// runtime then exits with status 0 and the remaining tests never run.
enum AppCopy {
    static let marker = "ROLEBAND_TEST_COPY_REPORT"
    /// Where this process writes what it saw, when it is the copy.
    static var report: URL? { ProcessInfo.processInfo.environment[marker].map { URL(fileURLWithPath: $0) } }

    /// Runs `test` alone in a copy and returns the lines it reported.
    static func run(_ test: String) async throws -> [String] {
        let arguments = ProcessInfo.processInfo.arguments
        let flag = try #require(arguments.firstIndex(of: "--test-bundle-path"), "not started by `swift test`")
        let bundle = try #require(arguments.dropFirst(flag + 1).first)
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("app-copy-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let report = folder.appendingPathComponent("report"), log = folder.appendingPathComponent("log")
        FileManager.default.createFile(atPath: log.path, contents: nil)
        let output = try FileHandle(forWritingTo: log)
        defer { try? output.close() }
        let copy = Process()
        copy.executableURL = URL(fileURLWithPath: arguments[0])
        copy.arguments = ["--test-bundle-path", bundle, "--filter", test, bundle, "--testing-library", "swift-testing"]
        copy.environment = ProcessInfo.processInfo.environment.merging([marker: report.path]) { $1 }
        copy.standardInput = FileHandle.nullDevice
        copy.standardOutput = output
        copy.standardError = output
        try copy.run()
        defer { if copy.isRunning { copy.terminate() } }
        var said: String { (try? String(contentsOf: log, encoding: .utf8)) ?? "" }
        var lines: [String] {
            ((try? String(contentsOf: report, encoding: .utf8)) ?? "").split(separator: "\n").map(String.init)
        }
        do {
            while copy.isRunning { try await Task.sleep(for: .milliseconds(20)) }
        } catch {
            Issue.record("the copy did not end; its report so far: \(lines), and it said: \(said)")
            throw error
        }
        try #require(copy.terminationStatus == 0, "the copy's report: \(lines), and it said: \(said)")
        return lines
    }

    /// Runs the main thread in AppKit's event loop, as the app does, until the process ends.
    @MainActor static func runApp() async {
        await withCheckedContinuation { running in
            RunLoop.main.perform {
                running.resume()
                MainActor.assumeIsolated { NSApplication.shared.run() }
            }
        }
    }
}
