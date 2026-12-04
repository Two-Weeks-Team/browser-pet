import CoreImage
import Foundation
import MLX
import MLXHuggingFace
import MLXLMCommon
import MLXVLM
import Tokenizers

/// The core owns the database and sends bounded model inputs only through private pipes.
@main
enum LocalModelBridge {
    private struct Request: Decodable {
        let text: String?
        let jpeg: Data?
    }

    private struct Reply: Encodable {
        var vector: [Float]?
        var error: String?
    }

    private enum PipeError: Error {
        case incompleteFrame
        case invalidSize
    }

    private static func required(_ count: Int, from input: FileHandle, allowEnd: Bool = false) throws -> Data? {
        var data = Data()
        while data.count < count {
            guard let next = try input.read(upToCount: count - data.count), !next.isEmpty else {
                if allowEnd && data.isEmpty { return nil }
                throw PipeError.incompleteFrame
            }
            data.append(next)
        }
        return data
    }

    private static func frame(from input: FileHandle) throws -> Data? {
        guard let header = try required(4, from: input, allowEnd: true) else { return nil }
        let size = header.enumerated().reduce(0) { $0 | (Int($1.element) << (8 * $1.offset)) }
        guard (1...1_000_000).contains(size) else { throw PipeError.invalidSize }
        return try required(size, from: input)
    }

    private static func send(_ reply: Reply, to output: FileHandle) throws {
        let encoded = try JSONEncoder().encode(reply)
        var size = UInt32(encoded.count).littleEndian
        try withUnsafeBytes(of: &size) { bytes in
            try output.write(contentsOf: Data(bytes))
        }
        try output.write(contentsOf: encoded)
    }

    static func main() async throws {
        guard CommandLine.arguments.count == 2 else { throw PipeError.invalidSize }
        let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        let input = FileHandle.standardInput
        let output = FileHandle.standardOutput
        Memory.cacheLimit = 0
        var embedder: EmbeddingGemma2Embedding?
        while let payload = try frame(from: input) {
            let reply: Reply
            do {
                let request = try JSONDecoder().decode(Request.self, from: payload)
                if embedder == nil {
                    embedder = try await EmbeddingGemma2Embedding(
                        modelDirectory: directory,
                        tokenizerLoader: #huggingFaceTokenizerLoader(),
                        loadAudio: false
                    )
                }
                guard let embedder else { throw PipeError.invalidSize }
                let vector: [Float]
                if let text = request.text, request.jpeg == nil, !text.isEmpty {
                    vector = try await embedder.embed(.init(text: text), task: .none, dimensions: 256)
                } else if let bytes = request.jpeg, request.text == nil,
                          let image = CIImage(data: bytes), image.extent.width <= 256, image.extent.height <= 256 {
                    vector = try await embedder.embed(.init([.image(.ciImage(image))]), task: .none, dimensions: 256)
                } else {
                    throw PipeError.invalidSize
                }
                guard vector.count == 256, vector.allSatisfy(\.isFinite) else { throw PipeError.invalidSize }
                reply = Reply(vector: vector)
            } catch {
                reply = Reply(error: "model_unavailable")
            }
            try send(reply, to: output)
        }
    }
}
