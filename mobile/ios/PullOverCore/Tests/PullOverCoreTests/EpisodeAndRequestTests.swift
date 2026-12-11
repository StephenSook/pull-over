import Foundation
import Testing
@testable import PullOverCore

@Suite("Drive log episodes")
struct EpisodeTrackerTests {
    private let t0 = Date(timeIntervalSince1970: 1_765_400_000)

    private func live(_ state: WarningState, pattern: SirenPattern = .none, source: StateSource = .live) -> LinkDisplay {
        .live(LiveInfo(
            object: CarState(seq: 1, bootID: "b", state: state, pattern: pattern, source: source),
            receivedAtMs: 0, lastKnown: nil
        ))
    }

    @Test func aSirenClearedOnALiveLink() {
        var tracker = EpisodeTracker()
        #expect(tracker.observe(live(.listening), atMs: 0, wallClock: t0) == nil)
        #expect(tracker.observe(live(.siren, pattern: .none), atMs: 1_000, wallClock: t0.addingTimeInterval(1)) == nil)
        #expect(tracker.observe(live(.siren, pattern: .wail), atMs: 1_500, wallClock: t0) == nil)
        let record = tracker.observe(live(.clearing), atMs: 9_250, wallClock: t0)
        #expect(record == SirenEpisodeRecord(
            startedAt: t0.addingTimeInterval(1), durationMs: 8_250, pattern: .wail, source: .live,
            linkStayedLive: true, endReason: .stateChanged(.clearing)
        ))
        #expect(tracker.open == nil)
    }

    @Test func aSirenCutByALostLinkIsMarkedNotLive() {
        var tracker = EpisodeTracker()
        _ = tracker.observe(live(.siren, pattern: .yelp, source: .replay), atMs: 0, wallClock: t0)
        let record = tracker.observe(.lost(LostInfo(lastHeardMs: 100, lastObject: nil, reconnecting: false)), atMs: 1_600, wallClock: t0)
        #expect(record?.linkStayedLive == false)
        #expect(record?.endReason == .linkLost)
        #expect(record?.source == .replay)
        #expect(record?.durationMs == 1_600)
    }

    @Test func linkErrorsAndDriveEnds() {
        var tracker = EpisodeTracker()
        _ = tracker.observe(live(.siren), atMs: 0, wallClock: t0)
        #expect(tracker.observe(.error(.malformed("x")), atMs: 500, wallClock: t0)?.endReason == .linkError)
        _ = tracker.observe(live(.siren), atMs: 1_000, wallClock: t0)
        let ended = tracker.finish(atMs: 3_000)
        #expect(ended?.endReason == .driveEnded)
        #expect(ended?.linkStayedLive == true)
        #expect(tracker.finish(atMs: 4_000) == nil)
    }

    @Test func endReasonsRoundTripThroughStorage() {
        let reasons: [SirenEpisodeRecord.EndReason] = [.linkLost, .linkError, .driveEnded] + WarningState.allCases.map { .stateChanged($0) }
        for reason in reasons {
            #expect(SirenEpisodeRecord.EndReason(storageValue: reason.storageValue) == reason)
        }
        #expect(SirenEpisodeRecord.EndReason(storageValue: "state:NOPE") == nil)
    }
}

@Suite("Pairing codes")
struct PairingTests {
    @Test func canonicalQRForm() throws {
        let info = try #require(PairingParser.parse("http://192.168.1.20:8080/?pair=ab12"))
        #expect(info.baseURL.absoluteString == "http://192.168.1.20:8080")
        #expect(info.code == "AB12")
        #expect(info.stateURL.absoluteString == "http://192.168.1.20:8080/state")
        #expect(info.settingsURL.absoluteString == "http://192.168.1.20:8080/settings")
        #expect(info.displayAddress == "192.168.1.20:8080")
    }

    @Test func pulloverSchemeAndJSONForms() throws {
        let scheme = try #require(PairingParser.parse("pullover://pair?url=http%3A%2F%2F10.0.0.5%3A9000&code=QX7K"))
        #expect(scheme.baseURL.absoluteString == "http://10.0.0.5:9000")
        #expect(scheme.code == "QX7K")
        let json = try #require(PairingParser.parse("{\"url\":\"http://car.local:8080\",\"code\":\"z9z9\"}"))
        #expect(json.baseURL.absoluteString == "http://car.local:8080")
        #expect(json.code == "Z9Z9")
    }

    @Test func typedAddressesDefaultToPort8080() throws {
        #expect(PairingParser.parse("192.168.1.20")?.baseURL.absoluteString == "http://192.168.1.20:8080")
        #expect(PairingParser.parse(" 127.0.0.1:8123 ", typedCode: "abcd")?.code == "ABCD")
        #expect(PairingParser.parse("127.0.0.1:8123")?.baseURL.absoluteString == "http://127.0.0.1:8123")
        #expect(PairingParser.parse("http://[::1]:8080")?.displayAddress == "[::1]:8080")
        // A path is dropped: the endpoints are fixed by the protocol.
        #expect(PairingParser.parse("http://10.0.0.2:8080/state")?.baseURL.absoluteString == "http://10.0.0.2:8080")
    }

    @Test(arguments: ["", "   ", "ftp://10.0.0.1", "http://", "http://user:pw@10.0.0.1:8080", "10.0.0.1:99999", "not a host", "{\"code\":\"AB12\"}", "pullover://pair?code=AB12"])
    func refusesBadAddresses(text: String) {
        #expect(PairingParser.parse(text) == nil)
    }

    @Test func badCodesAreDroppedNotGuessed() {
        #expect(PairingParser.parse("10.0.0.1", typedCode: "a")?.code == nil)
        #expect(PairingParser.parse("10.0.0.1", typedCode: "AB-12")?.code == nil)
        #expect(PairingParser.parse("10.0.0.1", typedCode: "ABCDEFGHIJKLM")?.code == nil)
        #expect(PairingParser.parse("10.0.0.1")?.code == nil)
    }
}

@Suite("Settings and health replies")
struct RequestTests {
    @Test func settingsBodyMatchesTheProtocol() {
        #expect(String(decoding: SettingsRequest.body(side: .left), as: UTF8.self) == "{\"v\":1,\"side\":\"left\"}")
    }

    @Test func settingsReplies() {
        func reply(_ status: Int, _ body: String) -> SettingsAnswer {
            SettingsReplyParser.parse(status: status, body: Data(body.utf8))
        }
        #expect(reply(202, "{\"accepted\":true,\"reason\":\"side set to left\"}") == .accepted(reason: "side set to left"))
        #expect(reply(202, "{\"accepted\":true}") == .accepted(reason: nil))
        #expect(reply(202, "{\"accepted\":false,\"reason\":\"warning active\"}") == .refused(reason: "warning active"))
        #expect(reply(202, "{\"accepted\":false,\"reason\":\"\"}") == .refused(reason: nil))
        #expect(reply(202, "{\"accepted\":1}") == .malformedReply)
        #expect(reply(202, "{\"accepted\":\"yes\"}") == .malformedReply)
        #expect(reply(202, "{\"reason\":\"no field\"}") == .malformedReply)
        #expect(reply(202, "not json") == .malformedReply)
        #expect(reply(200, "{\"accepted\":true}") == .unexpectedStatus(200))
        #expect(reply(500, "") == .unexpectedStatus(500))
    }

    @Test func healthReplies() {
        func reply(_ status: Int, _ body: String) -> Result<HealthInfo, HealthProblem> {
            HealthReplyParser.parse(status: status, body: Data(body.utf8))
        }
        #expect(reply(200, "{\"v\":1,\"boot_id\":\"b7f3\",\"uptime_ms\":1200}") == .success(HealthInfo(v: 1, bootID: "b7f3", uptimeMs: 1_200)))
        #expect(reply(200, "{\"v\":2,\"boot_id\":\"b7f3\",\"uptime_ms\":1200}") == .failure(.unsupportedVersion(2)))
        #expect(reply(200, "{\"v\":1}") == .failure(.malformedReply))
        #expect(reply(503, "") == .failure(.unexpectedStatus(503)))
    }
}
