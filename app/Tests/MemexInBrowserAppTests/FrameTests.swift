import Foundation
import XCTest

@testable import MemexInBrowserApp

final class FrameTests: XCTestCase {
    func testFrameLengthLittleEndian() throws {
        let d = try Frame.encode(["type": "status"])
        XCTAssertEqual(Frame.decodeLength(d), UInt32(d.count - 4))
        XCTAssertEqual(Array(d.prefix(4)), [UInt8(d.count - 4), 0, 0, 0])
    }

    func testDecodeLengthNeedsFourBytes() {
        XCTAssertNil(Frame.decodeLength(Data([1, 0, 0])))
        XCTAssertEqual(Frame.decodeLength(Data([0x10, 0x27, 0, 0])), 10_000)
    }

    func testFrameBodyIsJSON() throws {
        let d = try Frame.encode(["type": "hello", "protocol": 1, "client": "cli"])
        let obj = try JSONSerialization.jsonObject(with: d.dropFirst(4)) as? [String: Any]
        XCTAssertEqual(obj?["type"] as? String, "hello")
        XCTAssertEqual(obj?["protocol"] as? Int, 1)
    }

    func testStatusDecodesFromCoreJSON() throws {
        let json = """
        {"type":"status","profiles":[{"profile_id":"p0","profile_name":"업무","connected":true},
         {"profile_id":"p1","profile_name":"개인","connected":false}],
         "soul_name":"보리","soul_version":"abc123def456","soul_error":null,"protocol":1,"version":"0.1.0"}
        """
        let st = try CoreStatus.decode(Data(json.utf8))
        XCTAssertEqual(st.connectedCount, 1)
        XCTAssertEqual(st.soulName, "보리")
        XCTAssertNil(st.soulError)
        XCTAssertEqual(st.version, "0.1.0")
        XCTAssertEqual(StatusLine.text(for: st), "연결된 프로필 1개 · 소울: 보리")
    }

    func testStatusLineShowsSoulErrorVerbatim() throws {
        let json = """
        {"profiles":[],"soul_name":"보리","soul_version":"x","soul_error":"rules.revisit.template: unknown placeholder {days}","version":"0.1.0"}
        """
        let st = try CoreStatus.decode(Data(json.utf8))
        XCTAssertEqual(StatusLine.error(for: st), "rules.revisit.template: unknown placeholder {days}")
    }

    func testPythonPathPrefersEnvironment() {
        let bundle = URL(fileURLWithPath: "/Applications/X.app/Contents/Resources")
        XCTAssertEqual(
            CoreProcess.pythonURL(environment: ["MIB_PYTHON": "/opt/py/bin/python3"], resources: bundle).path,
            "/opt/py/bin/python3")
        XCTAssertEqual(
            CoreProcess.pythonURL(environment: [:], resources: bundle).path,
            "/Applications/X.app/Contents/Resources/python/bin/python3")
    }

    func testHomeFollowsMIBHome() {
        XCTAssertEqual(Paths.home(environment: ["MIB_HOME": "/tmp/mib-x"]).path, "/tmp/mib-x")
        XCTAssertTrue(Paths.home(environment: [:]).path.hasSuffix("Library/Application Support/MemexInBrowser"))
        XCTAssertEqual(Paths.socket(home: URL(fileURLWithPath: "/tmp/h")).path, "/tmp/h/core.sock")
    }

    func testCoreRunsIsolated() {
        XCTAssertEqual(CoreProcess.arguments, ["-I", "-B", "-m", "memex_in_browser.cli", "run"])
    }

    func testExitCodeThreeIsNotAnError() {
        XCTAssertFalse(CoreProcess.isFailure(exitCode: 3))
        XCTAssertFalse(CoreProcess.isFailure(exitCode: 0))
        XCTAssertTrue(CoreProcess.isFailure(exitCode: 1))
    }
}
