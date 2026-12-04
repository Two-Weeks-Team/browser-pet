import Darwin
import Foundation
import XCTest

@testable import MemexInBrowserApp

/// A Unix socket that accepts connections and never answers, like a hung core.
private final class SilentServer {
    let path: String
    private let fd: Int32

    init() throws {
        path = "/tmp/mib-silent-\(getpid())-\(UInt32.random(in: 0...UInt32.max)).sock"
        unlink(path)
        fd = socket(AF_UNIX, SOCK_STREAM, 0)
        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        withUnsafeMutableBytes(of: &addr.sun_path) { buf in
            path.utf8CString.withUnsafeBytes { src in buf.copyMemory(from: src) }
        }
        let size = socklen_t(MemoryLayout<sockaddr_un>.size)
        let ok = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, size) }
        }
        guard ok == 0, listen(fd, 4) == 0 else { throw NSError(domain: "SilentServer", code: Int(errno)) }
    }

    deinit {
        close(fd)
        unlink(path)
    }
}

final class CoreClientTests: XCTestCase {
    func testStatusTimesOutWhenCoreDoesNotAnswer() async throws {
        let server = try SilentServer()
        let client = CoreClient(socketPath: server.path, timeout: 0.5)
        let start = Date()
        do {
            _ = try await client.status()
            XCTFail("status() should throw")
        } catch {}
        XCTAssertLessThan(Date().timeIntervalSince(start), 3.0)
    }

    func testStatusFailsFastWhenNoSocket() async {
        let client = CoreClient(socketPath: "/tmp/mib-no-such-\(getpid()).sock", timeout: 0.5)
        let start = Date()
        do {
            _ = try await client.status()
            XCTFail("status() should throw")
        } catch {}
        XCTAssertLessThan(Date().timeIntervalSince(start), 3.0)
    }
}
