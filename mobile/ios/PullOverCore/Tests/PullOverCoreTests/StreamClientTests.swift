#if canImport(Darwin)
import Foundation
import Testing
@testable import PullOverCore

/// An in-process mock of the bridge: a URLProtocol that answers each path
/// with a scripted status, content type and body chunks.
final class MockBridgeProtocol: URLProtocol, @unchecked Sendable {
    struct Script: Sendable {
        var status: Int
        var contentType: String
        var chunks: [Data]
        var contentLength: Int? = nil
        var expectedAuthorization: String? = nil
        var precedingStatuses: [Int] = []
    }

    private static let lock = NSLock()
    nonisolated(unsafe) private static var scripts: [String: Script] = [:]

    static func set(_ script: Script, forPath path: String) {
        lock.withLock { scripts[path] = script }
    }

    static func session() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [MockBridgeProtocol.self]
        return URLSession(configuration: config)
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let url = request.url, let script = Self.lock.withLock({ () -> Script? in
            guard var script = Self.scripts[url.path] else { return nil }
            if !script.precedingStatuses.isEmpty {
                let status = script.precedingStatuses.removeFirst()
                Self.scripts[url.path] = script
                script.status = status
            }
            return script
        }) else {
            client?.urlProtocol(self, didFailWithError: URLError(.cannotConnectToHost))
            return
        }
        let authorization = request.value(forHTTPHeaderField: "Authorization")
        if (request.httpMethod == "GET" && authorization != nil)
            || (script.expectedAuthorization != nil && authorization != script.expectedAuthorization) {
            client?.urlProtocol(self, didFailWithError: URLError(.userAuthenticationRequired))
            return
        }
        let response = HTTPURLResponse(
            url: url, statusCode: script.status, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": script.contentType].merging(
                script.contentLength.map { ["Content-Length": String($0)] } ?? [:], uniquingKeysWith: { $1 }
            )
        )!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        for chunk in script.chunks {
            client?.urlProtocol(self, didLoad: chunk)
        }
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

/// Collects what the client reports.
actor InputLog {
    private(set) var inputs: [LinkInput] = []
    func append(_ input: LinkInput) { inputs.append(input) }
}

@Suite("Stream client against an in-process mock bridge")
struct StreamClientTests {
    @Test func settingsRequireCodeAndSendItOnlyOnThePost() async {
        let base = URL(string: "http://mock.invalid:8090/auth")!
        let session = MockBridgeProtocol.session()
        let bare = BridgeRequests(pairing: PairingInfo(baseURL: base, code: nil), session: session)
        #expect(await bare.requestSide(.left) == .pairingCodeNeeded)

        let paired = BridgeRequests(pairing: PairingInfo(baseURL: base, code: "a-B"), session: session)
        MockBridgeProtocol.set(.init(
            status: 202, contentType: "application/json",
            chunks: [Data(#"{"accepted":true}"#.utf8)], expectedAuthorization: "Bearer a-B"
        ), forPath: "/auth/settings")
        MockBridgeProtocol.set(.init(
            status: 200, contentType: "application/json",
            chunks: [Data(#"{"v":1,"boot_id":"test","uptime_ms":5}"#.utf8)]
        ), forPath: "/auth/health")
        #expect(await paired.requestSide(.left) == .accepted(reason: nil))
        let health = try? await paired.health().get()
        #expect(health?.bootID == "test")
    }

    @Test(arguments: [[429], [429, 429], [401], [403]])
    func settingsRetryOnceOnlyWhenBusy(statuses: [Int]) async {
        let prefix = "/settings-retry-" + statuses.map(String.init).joined(separator: "-")
        let pairing = PairingInfo(baseURL: URL(string: "http://mock.invalid\(prefix)")!, code: String(UUID().uuidString.prefix(8)))
        let requests = BridgeRequests(pairing: pairing, session: MockBridgeProtocol.session())
        MockBridgeProtocol.set(.init(
            status: 202, contentType: "application/json",
            chunks: [Data(#"{"accepted":true}"#.utf8)], precedingStatuses: statuses
        ), forPath: "\(prefix)/settings")

        let start = ContinuousClock.now
        let answer = await requests.requestSide(.left)
        if statuses.first == 429 {
            #expect(start.duration(to: .now) >= .seconds(1))
        }
        let expected: SettingsAnswer = statuses == [429] ? .accepted(reason: nil) : .unexpectedStatus(statuses.last!)
        #expect(answer == expected)
    }

    private func client(path: String) -> StateStreamClient {
        StateStreamClient(stateURL: URL(string: "http://mock.invalid\(path)")!, session: MockBridgeProtocol.session())
    }

    /// Splits text into chunks of the given sizes, cycling.
    private func chunks(_ text: String, sizes: [Int]) -> [Data] {
        let bytes = Array(text.utf8)
        var out: [Data] = []
        var index = 0
        var turn = 0
        while index < bytes.count {
            let end = min(index + sizes[turn % sizes.count], bytes.count)
            out.append(Data(bytes[index..<end]))
            index = end
            turn += 1
        }
        return out
    }

    @Test func deliversItemsInOrderEvenWhenSplitMidLine() async {
        let body = "event: state\ndata: \(Fixture.json(seq: 1))\n\n: hb\n\nevent: state\r\ndata: \(Fixture.json(seq: 2, state: "SIREN", pattern: "wail"))\r\n\r\n"
        MockBridgeProtocol.set(.init(status: 200, contentType: "text/event-stream; charset=utf-8", chunks: chunks(body, sizes: [7, 1, 13, 3])), forPath: "/a/state")
        let log = InputLog()
        let heard = await client(path: "/a/state").connectOnce { await log.append($0); return true }
        let inputs = await log.inputs
        #expect(heard)
        #expect(inputs == [
            .connectionOpened,
            .item(.event(SSEEvent(type: "state", data: Fixture.json(seq: 1)))),
            .item(.comment("hb")),
            .item(.event(SSEEvent(type: "state", data: Fixture.json(seq: 2, state: "SIREN", pattern: "wail")))),
            .connectionClosed("Stream ended"),
        ])

        // The same inputs, fed to the monitor, end on a lost link once the stream ends.
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        var t = 0
        for input in inputs.dropLast() {
            t += 100
            monitor.handle(input, atMs: t)
        }
        #expect(monitor.display(atMs: t).isLiveSiren)
        monitor.handle(inputs.last!, atMs: t + 100)
        #expect(monitor.display(atMs: t + 100).liveObject == nil)
    }

    @Test func non200IsReportedAsAnHTTPStatus() async {
        MockBridgeProtocol.set(.init(status: 404, contentType: "text/plain", chunks: [Data("nope".utf8)]), forPath: "/b/state")
        let log = InputLog()
        let heard = await client(path: "/b/state").connectOnce { await log.append($0); return true }
        #expect(!heard)
        #expect(await log.inputs == [.httpStatus(404)])
    }

    @Test func aWrongContentTypeIsAProtocolFault() async {
        MockBridgeProtocol.set(.init(status: 200, contentType: "application/json", chunks: [Data(Fixture.json(seq: 1).utf8)]), forPath: "/c/state")
        let log = InputLog()
        _ = await client(path: "/c/state").connectOnce { await log.append($0); return true }
        #expect(await log.inputs == [.protocolFault("Not an event stream")])
    }

    @Test func malformedDataReachesTheMonitorAsALinkError() async {
        let body = "event: state\ndata: {\"v\":1,\"seq\":\n\n"
        MockBridgeProtocol.set(.init(status: 200, contentType: "text/event-stream", chunks: [Data(body.utf8)]), forPath: "/d/state")
        let log = InputLog()
        _ = await client(path: "/d/state").connectOnce { await log.append($0); return true }
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        for input in await log.inputs { monitor.handle(input, atMs: 10) }
        #expect(monitor.display(atMs: 10) == .error(.malformed("not a JSON object")))
    }

    @Test func anEndlessEventReachesTheMonitorAsALinkError() async {
        // 256 KiB of data lines and never a blank line: four times the cap.
        let line = "data: " + String(repeating: "x", count: 1_017) + "\n"
        let body = "event: state\n" + String(repeating: line, count: 256)
        MockBridgeProtocol.set(.init(status: 200, contentType: "text/event-stream", chunks: chunks(body, sizes: [4_096, 1_000])), forPath: "/big/state")
        let log = InputLog()
        let heard = await client(path: "/big/state").connectOnce { await log.append($0); return true }
        let inputs = await log.inputs
        #expect(!heard)
        #expect(inputs == [.connectionOpened, .protocolFault("An event was too large")])
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        for input in inputs { monitor.handle(input, atMs: 10) }
        #expect(monitor.display(atMs: 10) == .error(.protocolFault("An event was too large")))
    }

    @Test func anUnreachableBridgeIsAClosedConnection() async {
        let log = InputLog()
        _ = await client(path: "/no-script/state").connectOnce { await log.append($0); return true }
        let inputs = await log.inputs
        #expect(inputs.count == 1)
        guard case .connectionClosed = inputs.first else {
            Issue.record("expected connectionClosed, got \(inputs)")
            return
        }
    }

    @Test func settingsAndHealthGoThroughTheRightEndpoints() async {
        MockBridgeProtocol.set(.init(status: 202, contentType: "application/json", chunks: [Data("{\"accepted\":false,\"reason\":\"warning active\"}".utf8)]), forPath: "/settings")
        MockBridgeProtocol.set(.init(status: 200, contentType: "application/json", chunks: [Data("{\"v\":1,\"boot_id\":\"b7f3\",\"uptime_ms\":5}".utf8)]), forPath: "/health")
        let pairing = PairingInfo(baseURL: URL(string: "http://mock.invalid:8080")!, code: "a-B")
        let requests = BridgeRequests(pairing: pairing, session: MockBridgeProtocol.session())
        #expect(await requests.requestSide(.left) == .refused(reason: "warning active"))
        #expect(await requests.health() == .success(HealthInfo(v: 1, bootID: "b7f3", uptimeMs: 5)))
    }
}

@Suite("Health and settings replies are read through a cap")
struct ReplyCapTests {
    /// Each test uses its own path prefix, so tests can run side by side.
    private func requests(_ prefix: String, maxReplyBytes: Int = BridgeRequests.defaultMaxReplyBytes) -> BridgeRequests {
        let pairing = PairingInfo(baseURL: URL(string: "http://mock.invalid:8080/\(prefix)")!, code: "a-B")
        return BridgeRequests(pairing: pairing, session: MockBridgeProtocol.session(), maxReplyBytes: maxReplyBytes)
    }

    private func json(_ status: Int, _ chunks: [Data], contentLength: Int? = nil) -> MockBridgeProtocol.Script {
        .init(status: status, contentType: "application/json", chunks: chunks, contentLength: contentLength)
    }

    private let health = "{\"v\":1,\"boot_id\":\"b7f3\",\"uptime_ms\":5}"
    private let accepted = "{\"accepted\":true,\"reason\":\"side set to left\"}"

    /// Valid JSON of exactly `size` bytes: the reply padded with spaces.
    private func padded(_ text: String, to size: Int) -> Data {
        Data((text + String(repeating: " ", count: size - text.utf8.count)).utf8)
    }

    @Test func theCapIsAFewKiB() {
        #expect(BridgeRequests.defaultMaxReplyBytes == 4_096)
    }

    @Test func aHealthReplyOfExactlyTheCapIsRead() async {
        MockBridgeProtocol.set(json(200, [padded(health, to: 4_096)]), forPath: "/cap-health-at/health")
        #expect(await requests("cap-health-at").health() == .success(HealthInfo(v: 1, bootID: "b7f3", uptimeMs: 5)))
    }

    @Test func aHealthReplyOneByteOverTheCapIsRefused() async {
        MockBridgeProtocol.set(json(200, [padded(health, to: 4_097)]), forPath: "/cap-health-over/health")
        #expect(await requests("cap-health-over").health() == .failure(.problem(.replyTooLarge)))
    }

    @Test func anEndlessLookingHealthReplyIsRefused() async {
        // 1 MiB in 4 KiB chunks, with no declared length: 256 times the cap.
        let chunk = Data(repeating: UInt8(ascii: "x"), count: 4_096)
        MockBridgeProtocol.set(json(200, Array(repeating: chunk, count: 256)), forPath: "/cap-health-endless/health")
        #expect(await requests("cap-health-endless").health() == .failure(.problem(.replyTooLarge)))
    }

    @Test func aDeclaredLengthOverTheCapIsRefusedBeforeTheBodyIsRead() async {
        // The body itself is a good reply. Only the declared length is too large.
        MockBridgeProtocol.set(json(200, [Data(health.utf8)], contentLength: 1_048_576), forPath: "/cap-health-declared/health")
        #expect(await requests("cap-health-declared").health() == .failure(.problem(.replyTooLarge)))
        MockBridgeProtocol.set(json(202, [Data(accepted.utf8)], contentLength: 1_048_576), forPath: "/cap-settings-declared/settings")
        #expect(await requests("cap-settings-declared").requestSide(.left) == .replyTooLarge)
    }

    @Test func aSettingsReplyOfExactlyTheCapIsRead() async {
        MockBridgeProtocol.set(json(202, [padded(accepted, to: 4_096)]), forPath: "/cap-settings-at/settings")
        #expect(await requests("cap-settings-at").requestSide(.left) == .accepted(reason: "side set to left"))
    }

    @Test func aSettingsReplyOverTheCapIsRefusedNotTakenAsAnAnswer() async {
        // An "accepted" answer followed by padding past the cap is not an answer.
        MockBridgeProtocol.set(json(202, [padded(accepted, to: 4_097)]), forPath: "/cap-settings-over/settings")
        #expect(await requests("cap-settings-over").requestSide(.left) == .replyTooLarge)
        let chunk = Data(repeating: UInt8(ascii: "x"), count: 4_096)
        MockBridgeProtocol.set(json(202, Array(repeating: chunk, count: 256)), forPath: "/cap-settings-endless/settings")
        #expect(await requests("cap-settings-endless").requestSide(.right) == .replyTooLarge)
    }

    @Test func theCapCanBeSetAndCountsBytesExactly() async {
        let size = health.utf8.count
        MockBridgeProtocol.set(json(200, [Data(health.utf8)]), forPath: "/cap-exact/health")
        #expect(await requests("cap-exact", maxReplyBytes: size).health() == .success(HealthInfo(v: 1, bootID: "b7f3", uptimeMs: 5)))
        #expect(await requests("cap-exact", maxReplyBytes: size - 1).health() == .failure(.problem(.replyTooLarge)))
        #expect(await requests("cap-exact", maxReplyBytes: 0).health() == .failure(.problem(.replyTooLarge)))
    }

    @Test func aWrongStatusIsTheAnswerAndItsBodyIsNotRead() async {
        let chunk = Data(repeating: UInt8(ascii: "x"), count: 4_096)
        MockBridgeProtocol.set(json(503, Array(repeating: chunk, count: 256)), forPath: "/cap-status/health")
        MockBridgeProtocol.set(json(500, Array(repeating: chunk, count: 256)), forPath: "/cap-status/settings")
        #expect(await requests("cap-status").health() == .failure(.problem(.unexpectedStatus(503))))
        #expect(await requests("cap-status").requestSide(.left) == .unexpectedStatus(500))
    }

    @Test func anUnreachableCarIsStillUnreachable() async {
        guard case .failure(.unreachable) = await requests("cap-no-script").health() else {
            Issue.record("expected unreachable")
            return
        }
        guard case .unreachable = await requests("cap-no-script").requestSide(.left) else {
            Issue.record("expected unreachable")
            return
        }
    }
}
#endif
