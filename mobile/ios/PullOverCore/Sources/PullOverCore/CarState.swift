import Foundation

// The state object from docs/STATE-PROTOCOL.md, version 1 (CarState here,
// so it does not clash with SwiftUI.StateObject).

public enum WarningState: String, Sendable, CaseIterable, Codable {
    case inconclusive = "INCONCLUSIVE"
    case listening = "LISTENING"
    case siren = "SIREN"
    case clearing = "CLEARING"
    case noSound = "NO_SOUND"
    case held = "HELD"
    case restarting = "RESTARTING"
    case stateDown = "STATE_DOWN"

    /// STATE_DOWN and RESTARTING: the last known state is shown only with its age.
    public var isOutage: Bool { self == .stateDown || self == .restarting }
}

public enum SirenPattern: String, Sendable, CaseIterable, Codable {
    case wail, yelp, hilo, none
}

public enum Trend: String, Sendable, CaseIterable, Codable {
    case closer, passing, steady, unknown
}

public enum ReferenceStatus: String, Sendable, CaseIterable, Codable {
    case ok = "OK"
    case lost = "LOST"
    case none = "NONE"
}

public enum AIStatus: String, Sendable, CaseIterable, Codable {
    case on = "ON"
    case off = "OFF"
    case offline = "OFFLINE"
}

public enum PullOverSide: String, Sendable, CaseIterable, Codable {
    case right, left
}

public enum StateSource: String, Sendable, CaseIterable, Codable {
    case live = "LIVE"
    case replay = "REPLAY"
    case mixed = "MIXED"
    /// No input is selected (the microphone process has no source). Named
    /// `noInput`, not `none`, so it never reads as `Optional.none`.
    case noInput = "NONE"
}

public struct CarState: Sendable, Equatable, Codable {
    public var v: Int
    public var seq: Int
    public var bootID: String
    public var state: WarningState
    public var sinceMs: Int
    public var ageMs: Int
    public var pattern: SirenPattern
    public var trend: Trend
    public var ref: ReferenceStatus
    public var ai: AIStatus
    public var side: PullOverSide
    public var source: StateSource
    public var procs: [String: Int]
    public var qnx: String

    enum CodingKeys: String, CodingKey {
        case v, seq, state, pattern, trend, ref, ai, side, source, procs, qnx
        case bootID = "boot_id"
        case sinceMs = "since_ms"
        case ageMs = "age_ms"
    }

    public init(
        v: Int = 1, seq: Int, bootID: String, state: WarningState, sinceMs: Int = 0, ageMs: Int = 64,
        pattern: SirenPattern = .none, trend: Trend = .unknown, ref: ReferenceStatus = .ok, ai: AIStatus = .on,
        side: PullOverSide = .right, source: StateSource = .live, procs: [String: Int] = [:], qnx: String = ""
    ) {
        self.v = v
        self.seq = seq
        self.bootID = bootID
        self.state = state
        self.sinceMs = sinceMs
        self.ageMs = ageMs
        self.pattern = pattern
        self.trend = trend
        self.ref = ref
        self.ai = ai
        self.side = side
        self.source = source
        self.procs = procs
        self.qnx = qnx
    }
}

public enum StateParseError: Error, Equatable, Sendable {
    /// Not JSON, not an object, a missing field, a wrong type or a value outside the protocol.
    case malformed(String)
    /// `v` missing or not 1. Clients refuse other versions and show LINK ERROR.
    case unsupportedVersion(Int?)
}

public enum StateParser {
    public static let supportedVersion = 1

    public static func parse(_ text: String) -> Result<CarState, StateParseError> {
        parse(data: Data(text.utf8))
    }

    public static func parse(data: Data) -> Result<CarState, StateParseError> {
        guard let top = try? JSONSerialization.jsonObject(with: data), top is [String: Any] else {
            return .failure(.malformed("not a JSON object"))
        }
        let decoder = JSONDecoder()
        let version = (try? decoder.decode(VersionProbe.self, from: data))?.v
        guard version == supportedVersion else {
            return .failure(.unsupportedVersion(version))
        }
        let object: CarState
        do {
            object = try decoder.decode(CarState.self, from: data)
        } catch let DecodingError.keyNotFound(key, _) {
            return .failure(.malformed("missing \(key.stringValue)"))
        } catch let DecodingError.typeMismatch(_, context) {
            return .failure(.malformed("wrong type at \(context.codingPath.map(\.stringValue).joined(separator: "."))"))
        } catch let DecodingError.dataCorrupted(context) {
            return .failure(.malformed("bad value at \(context.codingPath.map(\.stringValue).joined(separator: "."))"))
        } catch let DecodingError.valueNotFound(_, context) {
            return .failure(.malformed("null at \(context.codingPath.map(\.stringValue).joined(separator: "."))"))
        } catch {
            return .failure(.malformed("undecodable"))
        }
        if object.seq < 0 { return .failure(.malformed("negative seq")) }
        if object.sinceMs < 0 { return .failure(.malformed("negative since_ms")) }
        if object.ageMs < 0 { return .failure(.malformed("negative age_ms")) }
        if object.procs.values.contains(where: { $0 < 0 }) { return .failure(.malformed("negative process id")) }
        if object.bootID.isEmpty { return .failure(.malformed("empty boot_id")) }
        let maxExactInteger = 9_007_199_254_740_991
        if [object.seq, object.sinceMs, object.ageMs].contains(where: { $0 > maxExactInteger })
            || object.procs.values.contains(where: { $0 > maxExactInteger }) {
            return .failure(.malformed("integer out of range"))
        }
        return .success(object)
    }

    private struct VersionProbe: Decodable {
        let v: Int?
        enum CodingKeys: String, CodingKey { case v }
        init(from decoder: Decoder) throws {
            let container = try decoder.container(keyedBy: CodingKeys.self)
            // A `v` that is not an integer (string, bool, float) is not version 1.
            v = try? container.decode(Int.self, forKey: .v)
        }
    }
}
