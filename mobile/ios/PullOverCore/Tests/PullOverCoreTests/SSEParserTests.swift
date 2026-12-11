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
