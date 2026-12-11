import Foundation

// Incremental Server-Sent Events parser (WHATWG event-stream rules):
// lines end in LF, CR or CRLF; a blank line dispatches the event; lines
// starting with ":" are comments. Comments and every event count as
// signs of life for the LINK LOST timer.

public struct SSEEvent: Sendable, Equatable {
    public var type: String
    public var data: String
    public var id: String?

    public init(type: String = "message", data: String, id: String? = nil) {
        self.type = type
        self.data = data
        self.id = id
    }
}

public enum SSEItem: Sendable, Equatable {
    case event(SSEEvent)
    case comment(String)
}

public enum SSEParserError: Error, Equatable, Sendable {
    case lineTooLong(limit: Int)
}

public struct SSEParser: Sendable {
    public static let defaultMaxLineBytes = 64 * 1024

    public let maxLineBytes: Int
    private var line: [UInt8] = []
    private var afterCR = false
    private var bomChecked = false
    private var bomPrefix: [UInt8] = []
    private var eventType = ""
    private var dataLines: [String] = []
    private var lastEventID: String?

    public init(maxLineBytes: Int = SSEParser.defaultMaxLineBytes) {
        self.maxLineBytes = maxLineBytes
    }

    /// Feeds a chunk and returns every item it completes, in order.
    public mutating func feed(_ bytes: some Sequence<UInt8>) throws -> [SSEItem] {
        var items: [SSEItem] = []
        for byte in bytes {
            if let item = try feed(byte: byte) {
                items.append(item)
            }
        }
        return items
    }

    /// Feeds one byte. Returns an item when this byte completes one.
    public mutating func feed(byte: UInt8) throws -> SSEItem? {
        if !bomChecked {
            // Strip a UTF-8 byte order mark at the very start of the stream.
            let bom: [UInt8] = [0xEF, 0xBB, 0xBF]
            bomPrefix.append(byte)
            if bomPrefix == Array(bom.prefix(bomPrefix.count)) {
                if bomPrefix.count == bom.count {
                    bomChecked = true
                    bomPrefix = []
                }
                return nil
            }
            bomChecked = true
            let pending = bomPrefix
            bomPrefix = []
            var result: SSEItem?
            for b in pending {
                if let item = try consume(b) { result = item }
            }
            return result
        }
        return try consume(byte)
    }

    private mutating func consume(_ byte: UInt8) throws -> SSEItem? {
        switch byte {
        case 0x0D: // CR
            afterCR = true
            return endLine()
        case 0x0A: // LF
            if afterCR {
                afterCR = false
                return nil
            }
            return endLine()
        default:
            afterCR = false
            if line.count >= maxLineBytes {
                line = []
                throw SSEParserError.lineTooLong(limit: maxLineBytes)
            }
            line.append(byte)
            return nil
        }
    }

    private mutating func endLine() -> SSEItem? {
        let text = String(decoding: line, as: UTF8.self)
        line = []
        return process(line: text)
    }

    private mutating func process(line text: String) -> SSEItem? {
        if text.isEmpty {
            return dispatch()
        }
        if text.hasPrefix(":") {
            var comment = String(text.dropFirst())
            if comment.hasPrefix(" ") { comment.removeFirst() }
            return .comment(comment)
        }
        let field: String
        var value: String
        if let colon = text.firstIndex(of: ":") {
            field = String(text[..<colon])
            value = String(text[text.index(after: colon)...])
            if value.hasPrefix(" ") { value.removeFirst() }
        } else {
            field = text
            value = ""
        }
        switch field {
        case "event":
            eventType = value
        case "data":
            dataLines.append(value)
        case "id":
            if !value.contains("\u{0}") { lastEventID = value }
        default:
            break // "retry" and unknown fields are ignored.
        }
        return nil
    }

    private mutating func dispatch() -> SSEItem? {
        defer {
            eventType = ""
            dataLines = []
        }
        guard !dataLines.isEmpty else { return nil }
        let type = eventType.isEmpty ? "message" : eventType
        return .event(SSEEvent(type: type, data: dataLines.joined(separator: "\n"), id: lastEventID))
    }
}
