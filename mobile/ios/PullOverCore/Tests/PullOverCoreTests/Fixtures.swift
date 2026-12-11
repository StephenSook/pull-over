import Foundation
@testable import PullOverCore

enum Fixture {
    /// A state object as the bridge would send it.
    static func json(
        v: String = "1", seq: Int, boot: String = "b7f3c2a1", state: String = "LISTENING",
        sinceMs: Int = 0, ageMs: Int = 64, pattern: String = "none", trend: String = "unknown",
        ref: String = "OK", ai: String = "ON", side: String = "right", source: String = "LIVE"
    ) -> String {
        """
        {"v":\(v),"seq":\(seq),"boot_id":"\(boot)","state":"\(state)","since_ms":\(sinceMs),"age_ms":\(ageMs),\
        "pattern":"\(pattern)","trend":"\(trend)","ref":"\(ref)","ai":"\(ai)","side":"\(side)","source":"\(source)",\
        "procs":{"mic":12345,"listener":12350},"qnx":"QNX qnxqemu 8.0.0 x86_64"}
        """
    }

    static func stateItem(_ json: String) -> LinkInput {
        .item(.event(SSEEvent(type: "state", data: json)))
    }

    static let heartbeat = LinkInput.item(.comment("hb"))

    /// mobile/ios in the source tree, independent of the test runner's cwd.
    static var iosRoot: URL {
        URL(fileURLWithPath: #filePath) // mobile/ios/PullOverCore/Tests/PullOverCoreTests/Fixtures.swift
            .deletingLastPathComponent() // -> PullOverCoreTests
            .deletingLastPathComponent() // -> Tests
            .deletingLastPathComponent() // -> PullOverCore
            .deletingLastPathComponent() // -> ios
    }

    /// The app's bundled resources, read from the source tree.
    static var appResourcesURL: URL {
        iosRoot.appending(path: "PullOver/Resources")
    }

    /// The app's bundled demo drive, read from the source tree.
    static var demoDriveURL: URL {
        appResourcesURL.appending(path: "\(DemoDrive.resourceName).jsonl")
    }
}

/// Characters banned from user-facing text: em dash, en dash, curly quotes.
let bannedCharacters: [Character] = ["\u{2014}", "\u{2013}", "\u{2018}", "\u{2019}", "\u{201C}", "\u{201D}"]

func containsBanned(_ text: String) -> Bool {
    text.contains { bannedCharacters.contains($0) }
}
