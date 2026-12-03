import AppKit
import Foundation

/// Starts and stops the Python core (`python -m memex_in_browser.cli run`).
final class CoreProcess: @unchecked Sendable {
    static let alreadyRunningExitCode: Int32 = 3
    /// -I: ignore PYTHON* variables and the user's site-packages; -B: write no .pyc into the signed bundle.
    static let arguments = ["-I", "-B", "-m", "memex_in_browser.cli", "run"]

    private let python: URL
    private let home: URL
    private var process: Process?
    private var stopping = false  // while the old core is being stopped, nothing starts a new one
    private let lock = NSLock()
    private(set) var lastExitCode: Int32?
    private var terminationObserver: NSObjectProtocol?

    init(python: URL, home: URL) {
        self.python = python
        self.home = home
    }

    static func pythonURL(environment: [String: String], resources: URL?) -> URL {
        if let p = environment["MIB_PYTHON"], !p.isEmpty { return URL(fileURLWithPath: p) }
        let base = resources ?? Bundle.main.resourceURL ?? URL(fileURLWithPath: "/")
        return base.appendingPathComponent("python/bin/python3")
    }

    /// Exit code 3 means another core already serves this data folder: not an error.
    static func isFailure(exitCode: Int32) -> Bool {
        exitCode != 0 && exitCode != alreadyRunningExitCode
    }

    func start() throws {
        lock.lock()
        defer { lock.unlock() }
        if stopping { return }
        if let p = process, p.isRunning { return }
        let p = Process()
        p.executableURL = python
        p.arguments = Self.arguments
        var env = ProcessInfo.processInfo.environment
        env["MIB_HOME"] = home.path
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        p.terminationHandler = { [weak self] proc in
            self?.lock.lock()
            self?.lastExitCode = proc.terminationStatus
            self?.lock.unlock()
        }
        try p.run()
        process = p
    }

    var isRunning: Bool {
        lock.lock()
        defer { lock.unlock() }
        return stopping || (process?.isRunning ?? false)
    }

    var pid: Int32? {
        lock.lock()
        defer { lock.unlock() }
        guard let p = process, p.isRunning else { return nil }
        return p.processIdentifier
    }

    /// Stop the core whenever the app quits, not only from the menu: AppleScript quit, logout and
    /// restart all post willTerminate.
    func stopOnTermination(center: NotificationCenter = .default) {
        terminationObserver = center.addObserver(forName: NSApplication.willTerminateNotification,
                                                 object: nil, queue: nil) { [weak self] _ in self?.stop() }
    }

    /// SIGTERM, then SIGKILL if the core has not exited after `timeout` seconds (a hung core, or one
    /// stopped with SIGSTOP, never handles SIGTERM). Returns once the process is gone or after a final
    /// 2 s wait; it never blocks without a limit.
    func stop(timeout: TimeInterval = 3) {
        lock.lock()
        let p = process
        process = nil
        stopping = p != nil
        lock.unlock()
        defer {
            lock.lock()
            stopping = false
            lock.unlock()
        }
        guard let p, p.isRunning else { return }
        p.terminate()  // SIGTERM: the core removes its socket and exits 0
        if !Self.waitForExit(p, timeout: timeout) {
            kill(p.processIdentifier, SIGKILL)
            _ = Self.waitForExit(p, timeout: 2)
        }
    }

    /// Stop the old core off the calling thread, then start a new one once the old one is gone.
    func restart(timeout: TimeInterval = 3) async throws {
        await Task.detached { [self] in self.stop(timeout: timeout) }.value
        try start()
    }

    private static func waitForExit(_ p: Process, timeout: TimeInterval) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while p.isRunning {
            if Date() >= deadline { return false }
            usleep(20_000)
        }
        return true
    }
}
