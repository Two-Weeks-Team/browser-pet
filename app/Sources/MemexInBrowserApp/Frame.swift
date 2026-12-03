import Foundation

/// The core's frame: a 4-byte little-endian length, then UTF-8 JSON.
struct Frame {
    enum FrameError: Error { case notJSONObject, tooLarge }

    static let maxLength: UInt32 = 1_000_000

    static func encode(_ obj: [String: Any]) throws -> Data {
        guard JSONSerialization.isValidJSONObject(obj) else { throw FrameError.notJSONObject }
        let body = try JSONSerialization.data(withJSONObject: obj)
        guard body.count <= Int(maxLength) else { throw FrameError.tooLarge }
        var length = UInt32(body.count).littleEndian
        var out = Data(bytes: &length, count: 4)
        out.append(body)
        return out
    }

    static func decodeLength(_ d: Data) -> UInt32? {
        guard d.count >= 4 else { return nil }
        let b = [UInt8](d.prefix(4))
        return UInt32(b[0]) | UInt32(b[1]) << 8 | UInt32(b[2]) << 16 | UInt32(b[3]) << 24
    }
}
