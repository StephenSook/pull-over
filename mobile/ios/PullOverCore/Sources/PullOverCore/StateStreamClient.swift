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
public struct BridgeRequests: Sendable {
    public let pairing: PairingInfo
    public let session: URLSession

    public init(pairing: PairingInfo, session: URLSession = BridgeRequests.makeSession()) {
        self.pairing = pairing
        self.session = session
    }

    public static func makeSession() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 4
        config.waitsForConnectivity = false
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: config)
    }

    public func health() async -> Result<HealthInfo, HealthCheckFailure> {
        do {
            let (data, response) = try await session.data(from: pairing.healthURL)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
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
            let (data, response) = try await session.data(for: request)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            return SettingsReplyParser.parse(status: status, body: data)
        } catch {
            return .unreachable(error.localizedDescription)
        }
    }
}

public enum HealthCheckFailure: Error, Sendable, Equatable {
    case problem(HealthProblem)
    case unreachable(String)
}
#endif
