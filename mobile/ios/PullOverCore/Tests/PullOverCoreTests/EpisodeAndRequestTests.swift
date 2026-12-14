import Foundation
import Testing
@testable import PullOverCore

@MainActor
struct PendingRequestTests {
    @Test func cancelPreventsALateSuccessFromSavingTheCar() async {
        let check = PendingRequest<Bool>()
        var saved = false
        var reply: CheckedContinuation<Bool, Never>?
        await withCheckedContinuation { started in
            check.start {
                await withCheckedContinuation {
                    reply = $0
                    started.resume()
                }
            } onReply: { saved = $0 }
        }
        let pending = check.task
        check.cancel()
        reply?.resume(returning: true)
        await pending?.value
        #expect(pending?.isCancelled == true)
        #expect(!saved)
        #expect(check.answer == nil)
    }

    @Test func aReplacementIgnoresThePreviousReplyAndCancelClearsTheAnswer() async {
        let request = PendingRequest<SettingsAnswer>()
        var resume: CheckedContinuation<SettingsAnswer, Never>?
        await withCheckedContinuation { started in
            request.start {
                await withCheckedContinuation {
                    resume = $0
                    started.resume()
                }
            }
        }
        let old = request.task
        request.start { .refused(reason: nil) }
        await request.task?.value
        resume?.resume(returning: .accepted(reason: nil))
        await old?.value
        #expect(request.answer == .refused(reason: nil))
        request.cancel()
        #expect(request.answer == nil)
        #expect(!request.isRunning)
    }
}

@Suite("Drive log episodes")
struct EpisodeTrackerTests {
    @Test func aFailedLogChangeIsRolledBackAndReported() {
        struct StorageFailure: Error {}
        var rollbacks = 0
        let failure = DriveLog.save({ throw StorageFailure() }, rollback: { rollbacks += 1 })
        #expect(failure == "Could not save this change to the drive log.")
        #expect(rollbacks == 1)
        #expect(DriveLog.save({}, rollback: { rollbacks += 1 }) == nil)
        #expect(rollbacks == 1)
    }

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

    @Test func placeholderSourceSurvivesTheDriveLogStorageValue() throws {
        var tracker = EpisodeTracker(isPlaceholder: true)
        let state = CarState(seq: 1, bootID: "demo", state: .siren, source: .replay)
        _ = tracker.observe(.live(LiveInfo(object: state, receivedAtMs: 0)), atMs: 0, wallClock: Date())
        let saved = tracker.finish(atMs: 100)
        let episode = try #require(saved)
        #expect(episode.storageSource == "PLACEHOLDER")
        #expect(SirenEpisodeRecord.storedSourceLabel(episode.storageSource) == Presenter.placeholderLabel)
        #expect(SirenEpisodeRecord.storedSourceLabel("REPLAY") == "REPLAY")
    }

}

@Suite("Pairing codes")
struct PairingTests {
    @Test func canonicalQRForm() throws {
        let info = try #require(PairingParser.parse("http://192.168.1.20:8090/?pair=ab12"))
        #expect(info.baseURL.absoluteString == "http://192.168.1.20:8090")
        #expect(info.code == "ab12")
        #expect(info.stateURL.absoluteString == "http://192.168.1.20:8090/state")
        #expect(info.settingsURL.absoluteString == "http://192.168.1.20:8090/settings")
        #expect(info.displayAddress == "192.168.1.20:8090")
    }

    @Test func typedAddressesDefaultToPort8090() {
        #expect(PairingParser.parse("192.168.1.20")?.baseURL.absoluteString == "http://192.168.1.20:8090")
        #expect(PairingParser.parse(" 127.0.0.1:8123 ", typedCode: "abcd")?.code == "abcd")
        #expect(PairingParser.parse("127.0.0.1:8123")?.baseURL.absoluteString == "http://127.0.0.1:8123")
        #expect(PairingParser.parse("http://[::1]:8090")?.displayAddress == "[::1]:8090")
    }

    @Test(arguments: ["", "   ", "ftp://10.0.0.1", "http://", "http://user:pw@10.0.0.1:8090", "10.0.0.1:99999", "not a host", "{\"code\":\"AB12\"}", "pullover://pair?code=AB12"])
    func refusesBadAddresses(text: String) {
        #expect(PairingParser.parse(text) == nil)
    }

    @Test func rejectsInvalidTypedCodes() {
        #expect(PairingParser.check("10.0.0.1", typedCode: "AB 12") == .failure(.invalidCode))
        #expect(PairingParser.parse("10.0.0.1", typedCode: "a-b")?.code == "a-b")
        #expect(PairingParser.parse("10.0.0.1")?.code == nil)
    }
}

@Suite("Only this phone or a private network address is accepted")
struct PrivateAddressTests {
    @Test(arguments: [
        "localhost", "LOCALHOST", "127.0.0.1", "127.255.255.254",
        "10.0.0.1", "10.255.255.255", "172.16.0.1", "172.31.255.255", "192.168.0.1", "192.168.255.255",
        "169.254.10.20",
        "[::1]", "::1", "[fe80::1]", "fe80::1%en0", "[febf::1]", "[fd00::1]", "[fdff:1:2:3::4]",
        "car.local", "Pull-Over-7.LOCAL", "qnx.car.local",
    ])
    func acceptsHost(host: String) {
        #expect(PrivateNetwork.accepts(host: host))
    }

    @Test(arguments: [
        "", "8.8.8.8", "1.1.1.1", "11.0.0.1", "126.0.0.1", "128.0.0.1",
        "172.15.255.255", "172.32.0.1", "192.167.1.1", "192.169.1.1", "169.253.1.1", "169.255.1.1",
        // Forms the system resolver would read as some other address.
        "010.0.0.1", "127.1", "10.1", "2130706433", "0x7f.0.0.1", "10.0.0.256", "10.0.0", "10.0.0.1.",
        "example.com", "10.0.0.1.example.com", "192.168.1.20.example.com", "localhost.example.com",
        "car.local.example.com", "local", ".local", "-car.local", "car-.local", "car..local", "car_1.local", "localhost.",
        "[2001:db8::1]", "[fc00::1]", "[fec0::1]", "[ff02::1]", "[::]", "[::2]", "[::ffff:10.0.0.1]", "[::ffff:127.0.0.1]", "[fd00::1", "fe80::zz",
    ])
    func refusesHost(host: String) {
        #expect(!PrivateNetwork.accepts(host: host))
    }

    @Test(arguments: [
        ("8.8.8.8", "8.8.8.8:8090"),
        ("http://example.com:9000/?pair=AB12", "example.com:9000"),
        ("pullover://pair?url=http%3A%2F%2Fevil.example%3A8090&code=AB12", "evil.example:8090"),
        ("http://[2001:db8::1]:8090", "[2001:db8::1]:8090"),
        ("010.0.0.1", "010.0.0.1:8090"),
    ])
    func aPublicAddressIsRefusedByNameInEveryForm(text: String, shown: String) {
        #expect(PairingParser.check(text) == .failure(.notPrivate(address: shown)))
        #expect(PairingParser.parse(text) == nil)
    }

    @Test(arguments: [
        "http://192.168.1.20:8090/?pair=ab12", "pullover://pair?url=http%3A%2F%2F10.0.0.5%3A9000&code=QX7K",
        "http://[::1]:8090", "http://[fe80::1]:8090", "http://[fd12:3456::1]:8090", "localhost:8097", "169.254.1.1",
    ])
    func aPrivateAddressIsAcceptedInEveryForm(text: String) throws {
        let info = try PairingParser.check(text).get()
        #expect(PairingParser.parse(text) == info)
    }

    @Test(arguments: ["", "http://user:pw@10.0.0.1:8090", "10.0.0.1:99999", "not a host", "{\"code\":\"AB12\"}", "pullover://pair?code=AB12"])
    func aBrokenAddressIsNotAnAddress(text: String) {
        #expect(PairingParser.check(text) == .failure(.notAnAddress))
    }

    @Test func aSavedPairingIsCheckedAgainWhenLoaded() throws {
        let good = PairingInfo(baseURL: URL(string: "http://192.168.1.20:8090")!, code: "AB12")
        #expect(PairingParser.recheck(good) == good)
        let goodV6 = PairingInfo(baseURL: URL(string: "http://[fe80::1]:8090")!, code: nil)
        #expect(PairingParser.recheck(goodV6) == goodV6)
        // Saved before the rule, or an edited store.
        #expect(PairingParser.recheck(PairingInfo(baseURL: URL(string: "http://example.com:8090")!, code: "AB12")) == nil)
        #expect(PairingParser.recheck(PairingInfo(baseURL: URL(string: "http://8.8.8.8:8090")!, code: nil)) == nil)
        #expect(PairingParser.recheck(PairingInfo(baseURL: URL(string: "ftp://10.0.0.1")!, code: nil)) == nil)
        // A saved address must already be stripped of pairing data.
        #expect(PairingParser.recheck(PairingInfo(baseURL: URL(string: "http://10.0.0.1:8090/?pair=abcd")!, code: nil)) == nil)
        // The round trip through the store keeps a good pairing.
        let stored = try JSONEncoder().encode(good)
        #expect(PairingParser.recheck(try JSONDecoder().decode(PairingInfo.self, from: stored)) == good)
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
