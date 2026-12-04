import AppKit
import SwiftUI

@MainActor
final class AppModel: ObservableObject {
    @Published var line = "코어에 연결하는 중이에요."
    @Published var soulError: String?
    @Published var memoryError: String?
    @Published var reachable = false
    private var refreshing = false

    let home: URL
    let core: CoreProcess
    private let client: CoreClient
    private var timer: Timer?

    init() {
        let env = ProcessInfo.processInfo.environment
        home = Paths.home(environment: env)
        core = CoreProcess(executable: CoreProcess.coreURL(environment: env, executable: Bundle.main.executableURL),
                           home: home, memoryKey: try? MemoryKeychain.loadOrCreate(home: home))
        client = CoreClient(socketPath: Paths.socket(home: home).path)
        core.stopOnTermination()
        startCore()
        timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
            Task { @MainActor in await self?.refresh() }
        }
        Task { await refresh() }
    }

    func startCore() {
        do {
            try core.start()
        } catch {
            line = "코어를 시작하지 못했어요: \(error.localizedDescription)"
        }
    }

    func restartCore() {
        // Waiting for the old core happens off the main thread, so the menu stays responsive.
        Task {
            do {
                try await core.restart()
            } catch {
                line = "코어를 시작하지 못했어요: \(error.localizedDescription)"
            }
            try? await Task.sleep(for: .milliseconds(500))
            await refresh()
        }
    }

    func refresh() async {
        guard !refreshing else { return }  // at most one request in flight
        refreshing = true
        defer { refreshing = false }
        do {
            let st = try await client.status()
            line = StatusLine.text(for: st)
            soulError = StatusLine.error(for: st)
            memoryError = st.memoryAvailable == false ? "기억 저장소를 열 수 없어요. 키체인을 확인한 뒤 앱을 다시 열어 주세요." : nil
            reachable = true
        } catch {
            reachable = false
            soulError = nil
            memoryError = nil
            line = "코어에 연결할 수 없어요."
            // The core died, or another app instance that owned it quit: start ours again.
            // If a core is already running elsewhere, ours exits with code 3 and nothing changes.
            if !core.isRunning { startCore() }
        }
    }

    func openSoul() {
        NSWorkspace.shared.open(Paths.soul(home: home))
    }

    func quit() {
        timer?.invalidate()
        NSApplication.shared.terminate(nil)  // willTerminate stops the core
    }
}

struct MenuContent: View {
    @ObservedObject var model: AppModel

    var body: some View {
        Text(model.line)
        if let err = model.soulError {
            Text(err)
        }
        if let err = model.memoryError {
            Text(err)
        }
        Divider()
        Button("soul.md 열기") { model.openSoul() }
        Button("코어 다시 시작") { model.restartCore() }
        Divider()
        Button("종료") { model.quit() }
            .keyboardShortcut("q")
    }
}

@main
struct MemexInBrowserApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        MenuBarExtra("Memex in Browser", systemImage: "cat") {
            MenuContent(model: model)
        }
    }
}
