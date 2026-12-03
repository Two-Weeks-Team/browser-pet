import AppKit
import XCTest
@testable import MemexInBrowserApp

final class CoreProcessTests: XCTestCase {
    private var dir: URL!

    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent("mib-proc-\(UUID().uuidString.prefix(8))")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        try? FileManager.default.removeItem(at: dir)
    }

    /// A stand-in for python that ignores its arguments and runs until terminated.
    private func fakePython() throws -> URL {
        let url = dir.appendingPathComponent("python3")
        try "#!/bin/sh\nexec sleep 30\n".write(to: url, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: url.path)
        return url
    }

    /// Quitting from outside the menu (AppleScript, logout, restart) must stop the core too.
    func testCoreStopsWhenAppWillTerminate() throws {
        let center = NotificationCenter()
        let core = CoreProcess(python: try fakePython(), home: dir)
        core.stopOnTermination(center: center)
        try core.start()
        XCTAssertTrue(core.isRunning)
        center.post(name: NSApplication.willTerminateNotification, object: nil)
        XCTAssertFalse(core.isRunning)
    }
}
