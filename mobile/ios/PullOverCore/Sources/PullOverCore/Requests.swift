import Foundation
import Observation

/// The owner cancels the previous request before replacing it or leaving the screen.
@MainActor
@Observable
public final class PendingRequest<Reply: Sendable> {
    private(set) var task: Task<Void, Never>?
    public private(set) var answer: Reply?
    public var isRunning: Bool { task != nil }

    public init() {}

    public func start(
        _ request: @escaping @MainActor () async -> Reply,
        onReply: @escaping @MainActor (Reply) -> Void = { _ in }
    ) {
        cancel()
        task = Task { [weak self] in
            guard !Task.isCancelled else { return }
            let reply = await request()
            guard let self, !Task.isCancelled else { return }
            self.task = nil
            self.answer = reply
            onReply(reply)
        }
    }

    public func cancel() {
        task?.cancel()
        task = nil
        answer = nil
    }
}

// POST /settings is a request, never a command. QNX answers 202 with
// {"accepted":true|false,"reason":"..."} and may refuse.

public enum SettingsRequest {
    public static func body(side: PullOverSide) -> Data {
        // Fixed key order keeps the body stable for tests and logs.
        Data("{\"v\":\(StateParser.supportedVersion),\"side\":\"\(side.rawValue)\"}".utf8)
    }
}

public enum SettingsAnswer: Sendable, Equatable {
    case pairingCodeNeeded
    case accepted(reason: String?)
    case refused(reason: String?)
    case unexpectedStatus(Int)
    case malformedReply
    /// The reply body was larger than the cap, so it was not read.
    case replyTooLarge
    case unreachable(String)
}

public enum SettingsReplyParser {
    public static func parse(status: Int, body: Data) -> SettingsAnswer {
        guard status == 202 else { return .unexpectedStatus(status) }
        guard let object = try? JSONSerialization.jsonObject(with: body) as? [String: Any],
              let acceptedValue = object["accepted"]
        else { return .malformedReply }
        // A JSON boolean only; numbers like 1 or 0 do not count as an answer.
        guard let accepted = acceptedValue as? Bool, isJSONBool(acceptedValue) else { return .malformedReply }
        var reason = object["reason"] as? String
        if reason?.isEmpty == true { reason = nil }
        return accepted ? .accepted(reason: reason) : .refused(reason: reason)
    }

    private static func isJSONBool(_ value: Any) -> Bool {
        #if canImport(Darwin)
        if let number = value as? NSNumber {
            return CFGetTypeID(number) == CFBooleanGetTypeID()
        }
        return false
        #else
        return type(of: value) == Bool.self
        #endif
    }
}

// GET /health answers 200 with {"v":1,"boot_id":"...","uptime_ms":N}.

public struct HealthInfo: Sendable, Equatable, Decodable {
    public var v: Int
    public var bootID: String
    public var uptimeMs: Int

    enum CodingKeys: String, CodingKey {
        case v
        case bootID = "boot_id"
        case uptimeMs = "uptime_ms"
    }
}

public enum HealthProblem: Error, Sendable, Equatable {
    case unexpectedStatus(Int)
    case malformedReply
    /// The reply body was larger than the cap, so it was not read.
    case replyTooLarge
    case unsupportedVersion(Int)
}

public enum HealthReplyParser {
    public static func parse(status: Int, body: Data) -> Result<HealthInfo, HealthProblem> {
        guard status == 200 else { return .failure(.unexpectedStatus(status)) }
        guard let info = try? JSONDecoder().decode(HealthInfo.self, from: body), !info.bootID.isEmpty, info.uptimeMs >= 0 else {
            return .failure(.malformedReply)
        }
        guard info.v == StateParser.supportedVersion else { return .failure(.unsupportedVersion(info.v)) }
        return .success(info)
    }
}
