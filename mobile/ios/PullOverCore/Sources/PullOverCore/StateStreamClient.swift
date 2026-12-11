#if canImport(Darwin)
import Foundation

// Reads GET /state (text/event-stream) and reports every connection event
// and SSE item to a sink, reconnecting with a short backoff until cancelled.
// It never interprets the state: LinkMonitor does that.

public struct StateStreamClient: Sendable {
    public let stateURL: URL
    public let session: URLSession
    public let backoffMs: [Int]

    public init(stateURL: URL, session: URLSession = StateStreamClient.makeSession(), backoffMs: [Int] = [500, 1_000, 2_000]) {
        self.stateURL = stateURL
        self.session = session
        self.backoffMs = backoffMs.isEmpty ? [1_000] : backoffMs
    }

    /// An ephemeral session. The 4 s idle timeout drops a stalled stream so a
    /// fresh connection is tried; the monitor shows LINK LOST after 1.5 s anyway.
    public static func makeSession() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 4
        config.timeoutIntervalForResource = 7 * 24 * 3_600
        config.waitsForConnectivity = false
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.httpMaximumConnectionsPerHost = 2
        return URLSession(configuration: config)
    }

    /// Runs until the calling task is cancelled.
    public func run(_ sink: @escaping @Sendable (LinkInput) async -> Void) async {
        var attempt = 0
        while !Task.isCancelled {
            let heardSomething = await connectOnce(sink)
            if Task.isCancelled { break }
            attempt = heardSomething ? 0 : attempt + 1
            let wait = backoffMs[min(max(attempt - 1, 0), backoffMs.count - 1)]
            do {
                try await Task.sleep(for: .milliseconds(wait))
            } catch {
                break
            }
        }
    }

    /// One connection. Returns true when at least one SSE item arrived.
    func connectOnce(_ sink: @escaping @Sendable (LinkInput) async -> Void) async -> Bool {
        var request = URLRequest(url: stateURL)
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
        var heard = false
        do {
            let (bytes, response) = try await session.bytes(for: request)
            guard let http = response as? HTTPURLResponse else {
                await sink(.protocolFault("Not an HTTP answer"))
                return false
            }
            guard http.statusCode == 200 else {
                await sink(.httpStatus(http.statusCode))
                return false
            }
            let contentType = (http.value(forHTTPHeaderField: "Content-Type") ?? "").lowercased()
            guard contentType.hasPrefix("text/event-stream") else {
                await sink(.protocolFault("Not an event stream"))
                return false
            }
            await sink(.connectionOpened)
            var parser = SSEParser()
            for try await byte in bytes {
                if let item = try parser.feed(byte: byte) {
                    heard = true
                    await sink(.item(item))
                }
            }
            await sink(.connectionClosed("Stream ended"))
        } catch is CancellationError {
            return heard
        } catch let error as SSEParserError {
            switch error {
            case .lineTooLong: await sink(.protocolFault("A line was too long"))
            case .eventTooLarge: await sink(.protocolFault("An event was too large"))
            }
        } catch let error as URLError where error.code == .cancelled {
            if !Task.isCancelled { await sink(.connectionClosed("Cancelled")) }
        } catch {
            if !Task.isCancelled { await sink(.connectionClosed(error.localizedDescription)) }
        }
        return heard
    }
}

/// One-shot requests: /health and POST /settings.
///
/// Both replies are a few dozen bytes of JSON. The body is read through a
/// cap, as the state stream is, so a host that answers without end can not
/// exhaust memory: a larger body is refused and the rest is never read.
public struct BridgeRequests: Sendable {
    /// Far above any real reply (about 60 bytes) and far below any harm.
    public static let defaultMaxReplyBytes = 4 * 1024

    public let pairing: PairingInfo
    public let session: URLSession
    public let maxReplyBytes: Int

    public init(
        pairing: PairingInfo,
        session: URLSession = BridgeRequests.makeSession(),
        maxReplyBytes: Int = BridgeRequests.defaultMaxReplyBytes
    ) {
        self.pairing = pairing
        self.session = session
        self.maxReplyBytes = max(0, maxReplyBytes)
    }

    public static func makeSession() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 4
        // A whole one-shot request ends within 10 s, however slowly it drips.
        config.timeoutIntervalForResource = 10
        config.waitsForConnectivity = false
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: config)
    }

    public func health() async -> Result<HealthInfo, HealthCheckFailure> {
        do {
            let (bytes, response) = try await session.bytes(from: pairing.healthURL)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            guard status == 200 else {
                // The status is the answer. The body is not read.
                bytes.task.cancel()
                return HealthReplyParser.parse(status: status, body: Data()).mapError { .problem($0) }
            }
            guard let data = try await Self.body(bytes, response: response, limit: maxReplyBytes) else {
                return .failure(.problem(.replyTooLarge))
            }
            return HealthReplyParser.parse(status: status, body: data).mapError { .problem($0) }
        } catch {
            return .failure(.unreachable(error.localizedDescription))
        }
    }

    public func requestSide(_ side: PullOverSide) async -> SettingsAnswer {
        var request = URLRequest(url: pairing.settingsURL)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = SettingsRequest.body(side: side)
        do {
            let (bytes, response) = try await session.bytes(for: request)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            guard status == 202 else {
                // The status is the answer. The body is not read.
                bytes.task.cancel()
                return SettingsReplyParser.parse(status: status, body: Data())
            }
            guard let data = try await Self.body(bytes, response: response, limit: maxReplyBytes) else {
                return .replyTooLarge
            }
            return SettingsReplyParser.parse(status: status, body: data)
        } catch {
            return .unreachable(error.localizedDescription)
        }
    }

    /// Reads a reply body of at most `limit` bytes. Nil when the body is
    /// larger: a declared length over the limit is refused before any byte is
    /// read, and an undeclared one as soon as the limit is passed. Either
    /// way the transfer is cancelled, so the rest never arrives.
    static func body(_ bytes: URLSession.AsyncBytes, response: URLResponse, limit: Int) async throws -> Data? {
        if response.expectedContentLength > Int64(limit) {
            bytes.task.cancel()
            return nil
        }
        var data = Data()
        for try await byte in bytes {
            if data.count >= limit {
                bytes.task.cancel()
                return nil
            }
            data.append(byte)
        }
        return data
    }
}

public enum HealthCheckFailure: Error, Sendable, Equatable {
    case problem(HealthProblem)
    case unreachable(String)
}
#endif
