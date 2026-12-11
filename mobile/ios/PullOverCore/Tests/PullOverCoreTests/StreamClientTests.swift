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
        guard let url = request.url, let script = Self.lock.withLock({ Self.scripts[url.path] }) else {
            client?.urlProtocol(self, didFailWithError: URLError(.cannotConnectToHost))
            return
        }
        let response = HTTPURLResponse(
            url: url, statusCode: script.status, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": script.contentType]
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
        let heard = await client(path: "/a/state").connectOnce { await log.append($0) }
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
        let heard = await client(path: "/b/state").connectOnce { await log.append($0) }
        #expect(!heard)
        #expect(await log.inputs == [.httpStatus(404)])
    }

    @Test func aWrongContentTypeIsAProtocolFault() async {
        MockBridgeProtocol.set(.init(status: 200, contentType: "application/json", chunks: [Data(Fixture.json(seq: 1).utf8)]), forPath: "/c/state")
        let log = InputLog()
        _ = await client(path: "/c/state").connectOnce { await log.append($0) }
        #expect(await log.inputs == [.protocolFault("Not an event stream")])
    }

    @Test func malformedDataReachesTheMonitorAsALinkError() async {
        let body = "event: state\ndata: {\"v\":1,\"seq\":\n\n"
        MockBridgeProtocol.set(.init(status: 200, contentType: "text/event-stream", chunks: [Data(body.utf8)]), forPath: "/d/state")
        let log = InputLog()
        _ = await client(path: "/d/state").connectOnce { await log.append($0) }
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
        let heard = await client(path: "/big/state").connectOnce { await log.append($0) }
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
        _ = await client(path: "/no-script/state").connectOnce { await log.append($0) }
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
        let pairing = PairingInfo(baseURL: URL(string: "http://mock.invalid:8080")!, code: nil)
        let requests = BridgeRequests(pairing: pairing, session: MockBridgeProtocol.session())
        #expect(await requests.requestSide(.left) == .refused(reason: "warning active"))
        #expect(await requests.health() == .success(HealthInfo(v: 1, bootID: "b7f3", uptimeMs: 5)))
    }
}
#endif
