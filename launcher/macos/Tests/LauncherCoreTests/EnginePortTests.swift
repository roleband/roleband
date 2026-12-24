import Darwin
import Foundation
import Testing
@testable import LauncherCore

/// Held while a test opens a socket and while a test starts a program. A program started through
/// Foundation's `Process` inherits every descriptor not yet marked close-on-exec, and one that keeps
/// a listening socket keeps its port taken after the test closed it.
let testSocketLock = NSLock()

extension Process {
    /// Starts the program while no test socket is being opened, so it inherits none.
    func runWithoutTestSockets() throws { try testSocketLock.withLock { try run() } }
}

/// Opens a socket that no program a test starts can inherit.
func testSocket(_ family: Int32) -> Int32 {
    testSocketLock.withLock {
        let fd = socket(family, SOCK_STREAM, IPPROTO_TCP)
        _ = fcntl(fd, F_SETFD, FD_CLOEXEC)
        return fd
    }
}

/// The ports of this test process, below the kernel's range for chosen ports (49152 and up): one block of
/// 1000, whose file it keeps locked until it ends, so test runs side by side on one Mac never share a port.
/// The file says how many the block has given, so a run starts after the ports the last one used, which can
/// still be in TIME_WAIT.
private final class PortBlock: @unchecked Sendable {
    private let lock = NSLock()
    private var file: Int32 = -1
    private var first = 0
    private var given = 0

    init() {
        let folder = FileManager.default.temporaryDirectory
        for first in stride(from: 30000, to: 49000, by: 1000) {
            let path = folder.appendingPathComponent("roleband-test-ports-\(first)").path
            let file = open(path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
            guard file >= 0 else { continue }
            guard flock(file, LOCK_EX | LOCK_NB) == 0 else { close(file); continue }
            self.file = file
            self.first = first
            given = (try? String(contentsOfFile: path, encoding: .utf8)).flatMap { Int($0) } ?? 0
            return
        }
    }

    func next() -> Int? {
        lock.withLock {
            guard file >= 0 else { return nil }
            let port = first + given * 2
            given = (given + 1) % 500
            let count = Array(String(format: "%03d", given).utf8)
            pwrite(file, count, count.count, 0)
            return port
        }
    }
}
private let portBlock = PortBlock()

/// A free loopback port, given once. No socket another test opens on port 0, or connects from, is given
/// it while a test closes it and looks again. Only even ports are given, so the next port up, which a
/// conflict suggests first, is no other test's. Nothing binds the port to look at it: a program being
/// started could hold on to that socket, and the test would find its own port taken.
func quietPort() throws -> Int {
    for _ in 0..<500 {
        guard let port = portBlock.next() else { break }
        if !EnginePort.browserRefused.contains(port) && refuses(port) { return port }
    }
    throw POSIXError(.EADDRINUSE)
}

/// Whether nothing listens on 127.0.0.1 at `port`. Only a refusal says so: macOS leaves a connection to a
/// listener whose queue is full unanswered, so the wait is short and no answer counts as taken.
private func refuses(_ port: Int) -> Bool {
    let fd = testSocket(AF_INET)
    defer { close(fd) }
    _ = fcntl(fd, F_SETFL, O_NONBLOCK)
    if connects(fd, to: port) { return false }
    guard errno == EINPROGRESS else { return errno == ECONNREFUSED }
    var answer = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
    guard poll(&answer, 1, 1000) == 1 else { return false }
    var problem: Int32 = 0
    var length = socklen_t(MemoryLayout<Int32>.size)
    return getsockopt(fd, SOL_SOCKET, SO_ERROR, &problem, &length) == 0 && problem == ECONNREFUSED
}

private func connects(_ fd: Int32, to port: Int) -> Bool {
    var address = sockaddr_in()
    address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
    address.sin_family = sa_family_t(AF_INET)
    address.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))
    address.sin_port = in_port_t(UInt16(port).bigEndian)
    return withUnsafePointer(to: &address) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) == 0 }
    }
}

/// A TCP listener on a free loopback port, owned by this test process.
final class Listener {
    let fd: Int32
    let port: Int
    init(address: String = "127.0.0.1", port: Int = 0) throws {
        let fd = testSocket(AF_INET)
        self.fd = fd
        var bound = sockaddr_in()
        bound.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        bound.sin_family = sa_family_t(AF_INET)
        bound.sin_addr = in_addr(s_addr: inet_addr(address))
        bound.sin_port = in_port_t(UInt16(port).bigEndian)
        let ok = withUnsafePointer(to: &bound) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) == 0 }
        }
        guard ok && listen(fd, 4) == 0 else {
            let problem = POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
            Darwin.close(fd)
            throw problem
        }
        var length = socklen_t(MemoryLayout<sockaddr_in>.size)
        _ = withUnsafeMutablePointer(to: &bound) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(fd, $0, &length) }
        }
        self.port = Int(UInt16(bigEndian: bound.sin_port))
    }
    func close() { Darwin.close(fd) }
}

/// Whether `condition` comes to hold once a test closed a socket. A program being started, by this test or
/// another, holds a copy of every open socket until it runs, close-on-exec or not, so the port is let go
/// a moment after the close. The limit stays well below the 30 s a port spends in TIME_WAIT, so a check
/// that wrongly calls such a port taken still fails.
func onceLetGo(_ condition: () async throws -> Bool) async throws -> Bool { try await eventually(within: 10, condition) }

@Test func aPortWhoseListenerTakesNoMoreConnectionsIsNotGivenToATest() throws {
    let listener = try Listener(port: try quietPort())
    var waiting: [Int32] = []
    defer { waiting.forEach { close($0) }; listener.close() }
    // More than the listener's queue holds, and it accepts none.
    for _ in 0..<16 {
        let fd = testSocket(AF_INET)
        _ = fcntl(fd, F_SETFL, O_NONBLOCK)
        _ = connects(fd, to: listener.port)
        waiting.append(fd)
    }
    #expect(!refuses(listener.port))
    #expect(refuses(try quietPort()))
}

@Test func aListeningPortIsNotFreeAndIsFreeAgainOnceItsProgramLetsGo() async throws {
    let listener = try Listener(port: try quietPort())
    #expect(!EnginePort.isFree(listener.port))
    listener.close()
    #expect(try await onceLetGo { EnginePort.isFree(listener.port) })
    #expect(!EnginePort.isFree(0) && !EnginePort.isFree(70000))
}

@Test func theProgramHoldingAPortIsNamedWhenItIsThisAccounts() async throws {
    let listener = try Listener(port: try quietPort())
    defer { listener.close() }
    #expect(EnginePort.listener(on: listener.port) == getpid())
    #expect(EnginePort.holder(of: listener.port) == EnginePort.name(getpid()))
    #expect(!(EnginePort.holder(of: listener.port) ?? "").isEmpty)
    let conflict = PortConflict.find(listener.port)
    #expect(conflict.port == listener.port && conflict.holder != nil)
    let suggestion = try #require(conflict.suggestion)
    #expect(suggestion > listener.port)
    #expect(try await onceLetGo { EnginePort.isFree(suggestion) })
}

@Test func nothingHoldsAPortNoProgramListensOn() async throws {
    let listener = try Listener(port: try quietPort())
    listener.close()
    #expect(try await onceLetGo { EnginePort.holder(of: listener.port) == nil })
}

@Test func aProgramThatHasQuitIsNotNamed() async throws {
    let program = Process()
    program.executableURL = URL(fileURLWithPath: "/usr/bin/true")
    try program.runWithoutTestSockets()
    try await program.reap()
    #expect(EnginePort.name(program.processIdentifier) == nil)
}

@Test func anAppIsNamedByItsBundleAndAnyOtherProgramByItsExecutable() throws {
    // This process is the test runner: a plain executable, or a helper inside Xcode's app bundle.
    let name = try #require(EnginePort.name(getpid()))
    let path = LaunchMode.executable(getpid())!
    if let app = path.pathComponents.first(where: { $0.hasSuffix(".app") }) { #expect(name == String(app.dropLast(4))) }
    else { #expect(name == path.lastPathComponent) }
}

@Test func theSuggestionIsTheFirstFreePortAfterTheTakenOne() {
    let taken: Set<Int> = [9001, 9002]
    #expect(EnginePort.suggestion(after: 9000, isFree: { !taken.contains($0) }) == 9003)
    #expect(EnginePort.suggestion(after: 9000, isFree: { _ in false }) == nil)
    #expect(EnginePort.suggestion(after: 65535, isFree: { _ in true }) == nil)
    #expect(EnginePort.suggestion(after: 80, isFree: { _ in true }) == 1024, "never a port that needs administrator rights")
    #expect(EnginePort.suggestion(after: 5999, isFree: { _ in true }) == 6001, "never a port browsers refuse to open")
    #expect(EnginePort.suggestion(after: 6664, isFree: { _ in true }) == 6670)
    #expect(EnginePort.usable(8010) && !EnginePort.usable(6000) && !EnginePort.usable(10080) && !EnginePort.usable(1023))
}

@Test func anInstallationOnAnotherPortKeepsItsIdentity() throws {
    let installation = try JSONDecoder().decode(Installation.self, from: Data(#"{"product":"roleband","instance":"0123456789abcdef01234567","api_origin":"http://127.0.0.1:8010","version":"0.2.0","format":1}"#.utf8))
    let moved = try installation.on(port: 8123)
    #expect(moved.apiOrigin == "http://127.0.0.1:8123")
    #expect(moved.instance == installation.instance && moved.version == installation.version && moved.product == installation.product)
    #expect(throws: ConnectionProblem.invalidInstallation) { try installation.on(port: 0) }
}

/// A TCP listener on an IPv6 address: ::1 by default, or every address, IPv6 only or dual-stack.
private final class IPv6Listener {
    let fd: Int32
    let port: Int
    /// Port 0 lets the kernel choose an unused port.
    init(port: Int = 0, address: in6_addr = in6addr_loopback, ipv6Only: Bool = true) throws {
        let fd = testSocket(AF_INET6)
        self.fd = fd
        var only: Int32 = ipv6Only ? 1 : 0
        setsockopt(fd, IPPROTO_IPV6, IPV6_V6ONLY, &only, socklen_t(MemoryLayout<Int32>.size))
        var bound = sockaddr_in6()
        bound.sin6_len = UInt8(MemoryLayout<sockaddr_in6>.size)
        bound.sin6_family = sa_family_t(AF_INET6)
        bound.sin6_addr = address
        bound.sin6_port = in_port_t(UInt16(port).bigEndian)
        let ok = withUnsafePointer(to: &bound) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in6>.size)) == 0 }
        }
        try #require(ok && listen(fd, 4) == 0, "could not listen on IPv6: \(errno)")
        var length = socklen_t(MemoryLayout<sockaddr_in6>.size)
        _ = withUnsafeMutablePointer(to: &bound) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(fd, $0, &length) }
        }
        self.port = Int(UInt16(bigEndian: bound.sin6_port))
    }
    func close() { Darwin.close(fd) }
}

@Test func aListenerOnAnotherAddressIsNotNamedAsTheHolder() async throws {
    let other = try IPv6Listener(port: try quietPort())
    defer { other.close() }
    // The port number is taken on ::1 only: 127.0.0.1 is free, and no program holds it.
    #expect(EnginePort.isFree(other.port))
    #expect(EnginePort.listener(on: other.port) == nil)
    var bound: Listener?
    #expect(try await onceLetGo { bound = try? Listener(port: other.port); return bound != nil }, "the check above let go of the port")
    let loopback = try #require(bound)
    defer { loopback.close() }
    #expect(EnginePort.listener(on: other.port) == getpid(), "the 127.0.0.1 listener is the holder")
}

@Test func thisAccountsListenersOnEveryAddressLeave127001FreeButThePortIsNeverOffered() throws {
    // The engine binds 127.0.0.1 with SO_REUSEADDR, and the kernel lets a specific address join a
    // port that a socket of the same account holds on every address. An engine already on such a
    // port still starts, and only a listener on 127.0.0.1 itself is named. A port to move to must
    // be unused, or the engine would take 127.0.0.1's connections from the other program.
    for (ipv6Only, label) in [(true, "IPv6-only"), (false, "dual-stack")] {
        let wildcard = try IPv6Listener(port: try quietPort(), address: in6addr_any, ipv6Only: ipv6Only)
        defer { wildcard.close() }
        #expect(EnginePort.isFree(wildcard.port), "a \(label) socket on every address")
        #expect(EnginePort.listener(on: wildcard.port) == nil, "a \(label) socket on every address")
        #expect(!EnginePort.isUnused(wildcard.port), "a \(label) socket on every address")
        #expect(EnginePort.suggestion(after: wildcard.port - 1) != wildcard.port, "a \(label) socket on every address")
    }
    let ipv4Wildcard = try Listener(address: "0.0.0.0", port: try quietPort())
    defer { ipv4Wildcard.close() }
    #expect(EnginePort.isFree(ipv4Wildcard.port), "an IPv4 socket on every address")
    #expect(EnginePort.listener(on: ipv4Wildcard.port) == nil)
    #expect(!EnginePort.isUnused(ipv4Wildcard.port), "an IPv4 socket on every address")
    #expect(EnginePort.suggestion(after: ipv4Wildcard.port - 1) != ipv4Wildcard.port)
    #expect(PortConflict.find(ipv4Wildcard.port - 1).suggestion != ipv4Wildcard.port)
}

@Test func aPortHeldOnEitherLoopbackAddressIsNotUnused() throws {
    let ipv4 = try Listener(port: try quietPort())
    defer { ipv4.close() }
    #expect(!EnginePort.isUnused(ipv4.port), "held on 127.0.0.1")
    let ipv6 = try IPv6Listener(port: try quietPort())
    defer { ipv6.close() }
    #expect(EnginePort.isFree(ipv6.port) && !EnginePort.isUnused(ipv6.port), "held on ::1")
    #expect(!EnginePort.isUnused(0) && !EnginePort.isUnused(70000))
}

@Test func aPortTheEngineJustLeftCountsAsUnused() async throws {
    // The side that closes first keeps the port in TIME_WAIT: moving back to the engine's last
    // port must not be refused for it.
    let server = try Listener(port: try quietPort())
    let client = testSocket(AF_INET)
    try #require(connects(client, to: server.port))
    // As for `testSocket`: a program another test starts must not inherit the connection and keep it open.
    let accepted = testSocketLock.withLock {
        let fd = accept(server.fd, nil, nil)
        if fd >= 0 { _ = fcntl(fd, F_SETFD, FD_CLOEXEC) }
        return fd
    }
    try #require(accepted >= 0)
    Darwin.close(accepted)
    server.close()
    // The end of the stream shows the engine's side closed first, so its port lingers in TIME_WAIT
    // once the client closes. A bounded read: a close that never arrives fails the test.
    var limit = timeval(tv_sec: Int(patience), tv_usec: 0)
    setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &limit, socklen_t(MemoryLayout<timeval>.size))
    var byte: UInt8 = 0
    #expect(recv(client, &byte, 1, 0) == 0, "the engine's close reaches the client")
    Darwin.close(client)
    #expect(try await onceLetGo { EnginePort.isUnused(server.port) })
}

@Test func onlyAListenerOn127001HoldsTheEnginesAddress() {
    func ipv4(_ address: String) -> in_sockinfo {
        var info = in_sockinfo()
        info.insi_vflag = UInt8(INI_IPV4)
        info.insi_laddr.ina_46.i46a_addr4.s_addr = inet_addr(address)
        return info
    }
    func ipv6(_ bytes: [UInt8]) -> in_sockinfo {
        var info = in_sockinfo()
        info.insi_vflag = UInt8(INI_IPV6)
        withUnsafeMutableBytes(of: &info.insi_laddr.ina_6) { $0.copyBytes(from: bytes) }
        return info
    }
    #expect(EnginePort.takesLoopback(ipv4("127.0.0.1")))
    #expect(!EnginePort.takesLoopback(ipv4("0.0.0.0")), "every address leaves room for 127.0.0.1")
    #expect(!EnginePort.takesLoopback(ipv4("192.168.1.20")))
    #expect(!EnginePort.takesLoopback(ipv4("127.0.0.2")))
    #expect(EnginePort.takesLoopback(ipv6([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xff, 127, 0, 0, 1])))
    #expect(!EnginePort.takesLoopback(ipv6([UInt8](repeating: 0, count: 16))))
    #expect(!EnginePort.takesLoopback(ipv6([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1])), "::1 is not 127.0.0.1")
}
