// swift-tools-version: 6.0
// PullOverCore: the state protocol client for the Pull Over phone app.
// Pure logic (parsing, link rules, episode tracking, replay) plus a
// Darwin-only stream client. No UI.
import PackageDescription

let package = Package(
    name: "PullOverCore",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [
        .library(name: "PullOverCore", targets: ["PullOverCore"]),
    ],
    targets: [
        .target(name: "PullOverCore"),
        .testTarget(name: "PullOverCoreTests", dependencies: ["PullOverCore"]),
    ]
)
