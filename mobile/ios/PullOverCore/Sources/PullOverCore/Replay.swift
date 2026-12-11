import Foundation

// Replay files: one recorded state object per line, each with an added
// `t_ms` field (time from the start of the recording). The demo drive plays
// them through the same LinkMonitor as a live link and sets `source` to
// REPLAY on every object.
//
// The recording holds state objects only, not the bridge's heartbeats, so the
// player sends its own heartbeat comments while it is running. Without them a
// quiet stretch in a recording would read as LINK LOST.

public struct ReplayLine: Sendable, Equatable {
    public var tMs: Int
    /// The state object as JSON, with `t_ms` removed and `source` set to REPLAY.
    public var json: String
}

public enum ReplayFileError: Error, Sendable, Equatable {
    case notAnObject(line: Int)
    case missingTime(line: Int)
    case timeWentBackwards(line: Int)
    case empty
}

public enum ReplayFile {
    public static let heartbeatEveryMs = 250

    public static func parse(_ text: String) throws(ReplayFileError) -> [ReplayLine] {
        var lines: [ReplayLine] = []
        var lastT = -1
        for (index, raw) in text.split(omittingEmptySubsequences: false, whereSeparator: \.isNewline).enumerated() {
            let lineNumber = index + 1
            let trimmed = raw.trimmingCharacters(in: .whitespaces)
            if trimmed.isEmpty { continue }
            guard let data = trimmed.data(using: .utf8),
                  var object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
            else { throw .notAnObject(line: lineNumber) }
            guard let t = object["t_ms"] as? Int, t >= 0 else { throw .missingTime(line: lineNumber) }
            guard t >= lastT else { throw .timeWentBackwards(line: lineNumber) }
            lastT = t
            object.removeValue(forKey: "t_ms")
            object["source"] = StateSource.replay.rawValue
            guard let out = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]),
                  let json = String(data: out, encoding: .utf8)
            else { throw .notAnObject(line: lineNumber) }
            lines.append(ReplayLine(tMs: t, json: json))
        }
        guard !lines.isEmpty else { throw .empty }
        return lines
    }

    /// The full timeline the player sends: one state event per line at its
    /// `t_ms`, and a heartbeat comment every `heartbeatMs` in between.
    public static func timeline(_ lines: [ReplayLine], heartbeatMs: Int = heartbeatEveryMs) -> [(tMs: Int, item: SSEItem)] {
        guard !lines.isEmpty else { return [] }
        var out: [(tMs: Int, item: SSEItem)] = []
        var next = 0
        var t = 0
        while next < lines.count {
            while next < lines.count, lines[next].tMs <= t {
                out.append((lines[next].tMs, .event(SSEEvent(type: "state", data: lines[next].json))))
                next += 1
            }
            // Heartbeats only while lines remain: the drive ends after the last one.
            if t > 0, next < lines.count { out.append((t, .comment("replay"))) }
            t += heartbeatMs
        }
        // Built in time order: a line at t_ms lands after the heartbeat before it
        // and before the heartbeat after it.
        return out
    }
}
