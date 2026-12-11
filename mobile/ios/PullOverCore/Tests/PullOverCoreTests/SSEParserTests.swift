import Foundation
import Testing
@testable import PullOverCore

@Suite("Server-Sent Events parsing")
struct SSEParserTests {
    private func parse(_ text: String) throws -> [SSEItem] {
        var parser = SSEParser()
        return try parser.feed(Array(text.utf8))
    }

    @Test func dispatchesOnABlankLine() throws {
        let items = try parse("event: state\ndata: {\"a\":1}\n\n")
        #expect(items == [.event(SSEEvent(type: "state", data: "{\"a\":1}"))])
    }

    @Test func noDispatchWithoutTheBlankLine() throws {
        #expect(try parse("event: state\ndata: x\n").isEmpty)
    }

    @Test func defaultTypeIsMessage() throws {
        #expect(try parse("data: hello\n\n") == [.event(SSEEvent(type: "message", data: "hello"))])
    }

    @Test func multipleDataLinesJoinWithNewlines() throws {
        #expect(try parse("data: a\ndata: b\ndata:c\n\n") == [.event(SSEEvent(data: "a\nb\nc"))])
    }

    @Test func handlesCRLFAndBareCR() throws {
        #expect(try parse("data: one\r\n\r\ndata: two\r\rdata: three\n\n") == [
            .event(SSEEvent(data: "one")),
            .event(SSEEvent(data: "two")),
            .event(SSEEvent(data: "three")),
        ])
    }

    @Test func commentsAreReported() throws {
        #expect(try parse(": hb 1200\n:\n") == [.comment("hb 1200"), .comment("")])
    }

    @Test func eventWithoutDataIsNotDispatched() throws {
        #expect(try parse("event: heartbeat\n\n").isEmpty)
        // The type does not leak into the next event.
        #expect(try parse("event: heartbeat\n\ndata: x\n\n") == [.event(SSEEvent(type: "message", data: "x"))])
    }

    @Test func emptyDataFieldStillDispatches() throws {
        #expect(try parse("data\n\n") == [.event(SSEEvent(data: ""))])
        #expect(try parse("data:\n\n") == [.event(SSEEvent(data: ""))])
    }

    @Test func idIsKeptAndUnknownFieldsIgnored() throws {
        #expect(try parse("id: 7\nretry: 3000\nfoo: bar\ndata: x\n\n") == [.event(SSEEvent(data: "x", id: "7"))])
    }

    @Test func onlyOneLeadingSpaceIsRemoved() throws {
        #expect(try parse("data:  two spaces\n\n") == [.event(SSEEvent(data: " two spaces"))])
    }

    @Test func byteAtATimeGivesTheSameResultAsOneChunk() throws {
        let text = "event: state\r\ndata: {\"seq\":1}\r\n\r\n: hb\r\ndata: é ünïcode\n\n"
        let whole = try parse(text)
        var parser = SSEParser()
        var items: [SSEItem] = []
        for byte in text.utf8 {
            if let item = try parser.feed(byte: byte) { items.append(item) }
        }
        #expect(items == whole)
        #expect(items.count == 3)
    }

    @Test func randomChunkSplitsGiveTheSameResult() throws {
        let text = String(repeating: "event: state\ndata: {\"seq\":12}\n\n: hb\n", count: 20)
        let whole = try parse(text)
        let bytes = Array(text.utf8)
        var generator = SplitMix(seed: 42)
        for _ in 0..<25 {
            var parser = SSEParser()
            var items: [SSEItem] = []
            var index = 0
            while index < bytes.count {
                let size = Int(generator.next() % 17) + 1
                let end = min(index + size, bytes.count)
                items += try parser.feed(bytes[index..<end])
                index = end
            }
            #expect(items == whole)
        }
    }

    @Test func stripsALeadingByteOrderMark() throws {
        let bytes: [UInt8] = [0xEF, 0xBB, 0xBF] + Array("data: x\n\n".utf8)
        var parser = SSEParser()
        #expect(try parser.feed(bytes) == [.event(SSEEvent(data: "x"))])
    }

    @Test func aLineThatNeverEndsIsAnError() {
        var parser = SSEParser(maxLineBytes: 16)
        #expect(throws: SSEParserError.lineTooLong(limit: 16)) {
            _ = try parser.feed(Array(String(repeating: "x", count: 40).utf8))
        }
    }

    // One event may not grow without end: a broken or hostile bridge that
    // never sends the blank line must not exhaust the phone's memory.

    @Test func anEventThatNeverEndsIsAnError() {
        var parser = SSEParser(maxLineBytes: 64, maxEventBytes: 256)
        let line = "data: " + String(repeating: "x", count: 40) + "\n"
        #expect(throws: SSEParserError.eventTooLarge(limit: 256)) {
            for _ in 0..<1_000 { _ = try parser.feed(Array(line.utf8)) }
        }
    }

    @Test func anOversizedEventAtTheDefaultLimitIsAnError() {
        // 1 MiB of short data lines and no blank line. Each line is far under
        // the line limit, so only the per-event limit can stop it.
        var parser = SSEParser()
        let line = Array(("data: " + String(repeating: "y", count: 1_018) + "\n").utf8)
        var fedBytes = 0
        var thrown: SSEParserError?
        do {
            for _ in 0..<1_024 {
                _ = try parser.feed(line)
                fedBytes += line.count
            }
        } catch {
            thrown = error as? SSEParserError
        }
        #expect(thrown == .eventTooLarge(limit: SSEParser.defaultMaxEventBytes))
        // It stopped at about the limit, not after the whole megabyte. The
        // bytes fed include each line's "data: " prefix, which is not held.
        #expect(fedBytes <= SSEParser.defaultMaxEventBytes + line.count)
    }

    @Test func aFloodOfEmptyDataLinesIsAnError() {
        // Empty values still cost one byte each, so the count is bounded too.
        var parser = SSEParser(maxEventBytes: 100)
        #expect(throws: SSEParserError.eventTooLarge(limit: 100)) {
            _ = try parser.feed(Array(String(repeating: "data\n", count: 500).utf8))
        }
    }

    @Test func theLineBeingReadCountsTowardTheEvent() {
        // 90 bytes are held, then a line with no end: the two together pass the cap.
        var parser = SSEParser(maxLineBytes: 1_000, maxEventBytes: 128)
        #expect(throws: SSEParserError.eventTooLarge(limit: 128)) {
            _ = try parser.feed(Array(("data: " + String(repeating: "a", count: 89) + "\n").utf8))
            _ = try parser.feed(Array(String(repeating: "b", count: 200).utf8))
        }
    }

    @Test func theEventCountResetsOnDispatch() throws {
        // Many events, each under the cap, together far over it: no error.
        var parser = SSEParser(maxEventBytes: 64)
        let one = "data: " + String(repeating: "z", count: 40) + "\n\n"
        let items = try parser.feed(Array(String(repeating: one, count: 50).utf8))
        #expect(items.count == 50)
    }

    @Test func anEventJustUnderTheLimitStillParses() throws {
        var parser = SSEParser(maxLineBytes: 1_000, maxEventBytes: 128)
        let value = String(repeating: "k", count: 100)
        #expect(try parser.feed(Array("data: \(value)\n\n".utf8)) == [.event(SSEEvent(data: value))])
    }

    @Test func theParserDropsTheOversizedEventAndCanGoOn() throws {
        var parser = SSEParser(maxEventBytes: 32)
        #expect(throws: SSEParserError.eventTooLarge(limit: 32)) {
            _ = try parser.feed(Array(String(repeating: "data: 0123456789\n", count: 10).utf8))
        }
        // Nothing of the dropped event leaks into the next one.
        #expect(try parser.feed(Array("\ndata: ok\n\n".utf8)) == [.event(SSEEvent(data: "ok"))])
    }
}

/// Small deterministic generator for chunk sizes.
struct SplitMix {
    private var state: UInt64
    init(seed: UInt64) { state = seed }
    mutating func next() -> UInt64 {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}
