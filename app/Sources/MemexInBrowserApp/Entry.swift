import Foundation
import SwiftUI

@main
enum MemexEntry {
    @MainActor
    static func main() {
        let args = CommandLine.arguments
        if args.dropFirst().first == "--delete-memory-key" {
            guard args.count == 3, args[2].hasPrefix("/") else {
                exit(2)
            }
            do {
                try MemoryKeychain.remove(home: URL(fileURLWithPath: args[2]))
            } catch {
                FileHandle.standardError.write(Data("Could not remove the Memex Keychain item.\n".utf8))
                exit(1)
            }
            return
        }
        MemexInBrowserApp.main()
    }
}
