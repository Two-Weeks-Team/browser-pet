// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "MemexInBrowserApp",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "MemexInBrowserApp", path: "Sources/MemexInBrowserApp"),
        .testTarget(
            name: "MemexInBrowserAppTests",
            dependencies: ["MemexInBrowserApp"],
            path: "Tests/MemexInBrowserAppTests"
        ),
    ]
)
