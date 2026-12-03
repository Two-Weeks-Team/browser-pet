import Foundation

enum Paths {
    static func home(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL {
        if let h = environment["MIB_HOME"], !h.isEmpty {
            return URL(fileURLWithPath: (h as NSString).expandingTildeInPath)
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/MemexInBrowser", isDirectory: true)
    }

    static func socket(home: URL) -> URL { home.appendingPathComponent("core.sock") }
    static func soul(home: URL) -> URL { home.appendingPathComponent("soul.md") }
}
