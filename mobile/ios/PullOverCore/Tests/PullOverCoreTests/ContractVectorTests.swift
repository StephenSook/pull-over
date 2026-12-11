import Foundation
import Testing
@testable import PullOverCore

@Suite("Shared state protocol")
struct ContractVectorTests {
    private struct Address: Decodable {
        struct Expected: Decodable {
            let ok: Bool?
            let url: String?
            let code: String?
            let reason: String?
        }
        let input: String
        let expect: Expected
    }

    private struct TimelineEvent: Decodable {
        let at_ms: Int
        let type: String
        let expect: String
        let frame: String?
        let status: Int?
        let content_type: String?
    }

    private func loadVectors() throws -> [String: Any] {
        // #filePath is this file in the checkout, independent of the test runner's cwd.
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appending(path: "docs/contract/vectors.json"))
        return try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    private func decode<T: Decodable>(_ type: T.Type, section: String, from vectors: [String: Any]) throws -> T {
        let raw = try #require(vectors[section])
        return try JSONDecoder().decode(type, from: JSONSerialization.data(withJSONObject: raw))
    }

    @Test func pairingAndAddresses() throws {
        let vectors = try loadVectors()
        for section in ["pairing", "addresses"] {
            let cases = try decode([Address].self, section: section, from: vectors)
            #expect(!cases.isEmpty)
            for row in cases {
                switch PairingParser.check(row.input) {
                case .success(let pairing):
                    #expect(row.expect.reason == nil, "\(row.input)")
                    if section == "addresses" {
                        #expect(row.expect.ok == true, "\(row.input)")
                    } else {
                        #expect(pairing.baseURL.absoluteString == row.expect.url, "\(row.input)")
                        #expect(pairing.code == row.expect.code, "\(row.input)")
                    }
                case .failure(let reason):
                    #expect(reason.reasonID == row.expect.reason, "\(row.input)")
                }
            }
        }
    }

    private func frame(_ name: String, from vectors: [String: Any]) throws -> LinkInput {
        let frames = try #require(vectors["frames"] as? [String: [String: Any]])
        let row = try #require(frames[name])
        if let text = row["text"] as? String { return Fixture.stateItem(text) }
        var object = try #require(vectors["base_frame"] as? [String: Any])
        if let omit = row["omit"] as? String { object.removeValue(forKey: omit) }
        if let patch = row["set"] as? [String: Any] { object.merge(patch) { _, new in new } }
        let data = try JSONSerialization.data(withJSONObject: object)
        return Fixture.stateItem(String(decoding: data, as: UTF8.self))
    }

    private func shown(_ display: LinkDisplay) -> String {
        switch display {
        case .idle: "IDLE"
        case .connecting: "CONNECTING"
        case .live: "LIVE"
        case .lost: "LOST"
        case .error: "ERROR"
        }
    }

    @Test func stateFrames() throws {
        let vectors = try loadVectors()
        let frames = try #require(vectors["frames"] as? [String: [String: Any]])
        for (name, row) in frames {
            var monitor = LinkMonitor()
            monitor.start(atMs: 0)
            monitor.handle(.connectionOpened, atMs: 0)
            if let after = row["after"] as? String {
                monitor.handle(try frame(after, from: vectors), atMs: 1)
            }
            monitor.handle(try frame(name, from: vectors), atMs: 2)
            #expect(shown(monitor.display(atMs: 2)) == (row["expect"] as? String), "\(name)")
        }
    }

    @Test func linkTimelines() throws {
        let vectors = try loadVectors()
        let timelines = try decode([String: [TimelineEvent]].self, section: "links", from: vectors)
        for (name, events) in timelines {
            var monitor = LinkMonitor()
            monitor.start(atMs: 0)
            for event in events {
                let input: LinkInput?
                switch event.type {
                case "open": input = .connectionOpened
                case "close": input = .connectionClosed("Test stream closed")
                case "heartbeat": input = Fixture.heartbeat
                case "frame": input = try frame(#require(event.frame), from: vectors)
                case "http_status":
                    let status = try #require(event.status)
                    input = try #require(StreamResponse.fault(status: status, contentType: "text/event-stream"))
                case "content_type":
                    let contentType = try #require(event.content_type)
                    input = try #require(StreamResponse.fault(status: 200, contentType: contentType))
                case "tick": input = nil
                default:
                    Issue.record("Unknown event \(event.type)")
                    continue
                }
                if let input { monitor.handle(input, atMs: event.at_ms) }
                #expect(shown(monitor.display(atMs: event.at_ms)) == event.expect, "\(name): \(event.type) at \(event.at_ms)")
            }
        }
    }
}
