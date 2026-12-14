import Foundation

// The client rules from docs/STATE-PROTOCOL.md as a pure state machine.
// Time is passed in (monotonic milliseconds) so tests drive it directly.

/// What the stream transport reports to the monitor.
public enum LinkInput: Sendable, Equatable {
    /// A connection to /state answered 200 with an event stream.
    case connectionOpened
    /// One parsed SSE item (event or comment).
    case item(SSEItem)
    /// The connection ended or could not be made.
    case connectionClosed(String)
    /// /state answered with a status other than 200.
    case httpStatus(Int)
    /// The stream broke the event-stream format (wrong content type, line too long).
    case protocolFault(String)
}

enum StreamResponse {
    static func fault(status: Int, contentType: String?) -> LinkInput? {
        guard status == 200 else { return .httpStatus(status) }
        let mediaType = contentType?.split(separator: ";", maxSplits: 1, omittingEmptySubsequences: false).first?
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return mediaType == "text/event-stream" ? nil : .protocolFault("Not an event stream")
    }
}

public enum LinkError: Sendable, Equatable {
    case malformed(String)
    case unsupportedVersion(Int?)
    case sequenceWentBackwards(from: Int, to: Int)
    case sequenceContentChanged
    case httpStatus(Int)
    case protocolFault(String)
}

public struct AcceptedState: Sendable, Equatable {
    public var object: CarState
    /// When this object was received.
    public var receivedAtMs: Int
    /// The last time the link confirmed this object was still current.
    public var confirmedAtMs: Int
}

public struct LastKnownState: Sendable, Equatable {
    public var object: CarState
    /// The last moment this state was known to be current.
    public var atMs: Int

    public init(object: CarState, atMs: Int) {
        self.object = object
        self.atMs = atMs
    }
}

public struct LiveInfo: Sendable, Equatable {
    public var object: CarState
    public var receivedAtMs: Int
    /// Set only when `object.state` is STATE_DOWN or RESTARTING.
    public var lastKnown: LastKnownState?

    public init(object: CarState, receivedAtMs: Int, lastKnown: LastKnownState? = nil) {
        self.object = object
        self.receivedAtMs = receivedAtMs
        self.lastKnown = lastKnown
    }
}

public struct LostInfo: Sendable, Equatable {
    /// Last time anything was heard from the car computer, if ever.
    public var lastHeardMs: Int?
    /// The last accepted state, kept only so a SIREN or CLEARING can be named with its age.
    public var lastObject: CarState?
    /// A connection is open again but no state has arrived on it yet.
    public var reconnecting: Bool
    /// When the silence began: the last thing heard, or the start of the
    /// drive when nothing was heard at all. For "No data for 2.0 s".
    public var silentSinceMs: Int?

    public init(lastHeardMs: Int?, lastObject: CarState?, reconnecting: Bool, silentSinceMs: Int? = nil) {
        self.lastHeardMs = lastHeardMs
        self.lastObject = lastObject
        self.reconnecting = reconnecting
        self.silentSinceMs = silentSinceMs ?? lastHeardMs
    }
}

public enum LinkDisplay: Sendable, Equatable {
    case idle
    case connecting
    case live(LiveInfo)
    case lost(LostInfo)
    case error(LinkError)

    /// True only for a SIREN on a live link.
    public var isLiveSiren: Bool {
        if case .live(let info) = self { return info.object.state == .siren }
        return false
    }

    public var liveObject: CarState? {
        if case .live(let info) = self { return info.object }
        return nil
    }
}

/// A reconnect can put CONNECTING between the last live state and a fault.
public struct DriveAlerts: Sendable {
    private var hadLink = false
    private var hadSiren = false

    public init() {}

    public mutating func observe(_ display: LinkDisplay) -> (clearSiren: Bool, playLinkLost: Bool) {
        switch display {
        case .live:
            let clear = hadSiren && !display.isLiveSiren
            hadSiren = display.isLiveSiren
            hadLink = true
            return (clear, false)
        case .lost, .error:
            let play = hadLink
            hadLink = false
            return (false, play)
        case .idle:
            self = DriveAlerts()
        case .connecting:
            break
        }
        return (false, false)
    }
}

public struct LinkMonitor: Sendable {
    public static let silenceLimitMs = 1_500

    /// Event types that carry a state object. Every other event type and every
    /// comment is a heartbeat.
    public static let stateEventTypes: Set<String> = ["state", "message"]

    public private(set) var isRunning = false
    public private(set) var restartCount = 0
    public private(set) var current: AcceptedState?

    private var startedAtMs = 0
    private var lastHeardMs: Int?
    private var connectionGeneration = 0
    private var awaitingState = true
    private var lastKnown: LastKnownState?
    private var error: LinkError?
    private var errorGeneration = 0
    /// The transport must close this connection when it receives a fault.
    public var streamFailed: Bool { error != nil && errorGeneration == connectionGeneration }

    public init() {}

    public mutating func start(atMs now: Int) {
        self = LinkMonitor()
        isRunning = true
        startedAtMs = now
    }

    public mutating func stop() {
        self = LinkMonitor()
    }

    public mutating func handle(_ input: LinkInput, atMs now: Int) {
        guard isRunning else { return }
        switch input {
        case .connectionOpened:
            connectionGeneration += 1
            awaitingState = true
        case .connectionClosed:
            awaitingState = true
        case .httpStatus(let code):
            awaitingState = true
            latch(.httpStatus(code))
        case .protocolFault(let reason):
            awaitingState = true
            latch(.protocolFault(reason))
        case .item(let item):
            guard !streamFailed else { return }
            lastHeardMs = now
            if case .event(let event) = item, Self.stateEventTypes.contains(event.type) {
                receiveState(event.data, at: now)
            } else {
                heartbeat(at: now)
            }
        }
    }

    /// The display for this moment. Pure: depends only on the inputs so far and `now`.
    public func display(atMs now: Int) -> LinkDisplay {
        guard isRunning else { return .idle }
        if let error { return .error(error) }
        let heard = lastHeardMs ?? startedAtMs
        let silent = now - heard >= Self.silenceLimitMs
        if silent {
            return .lost(LostInfo(
                lastHeardMs: current?.confirmedAtMs ?? lastHeardMs,
                lastObject: current?.object,
                reconnecting: false,
                silentSinceMs: heard
            ))
        }
        guard !awaitingState, let current else { return .connecting }
        let outageContext = current.object.state.isOutage ? lastKnown : nil
        return .live(LiveInfo(object: current.object, receivedAtMs: current.receivedAtMs, lastKnown: outageContext))
    }

    // MARK: - Private

    /// A heartbeat on a connection that already delivered a state confirms that
    /// state is still current (events on one connection arrive in order).
    private mutating func heartbeat(at now: Int) {
        if !awaitingState, var state = current {
            state.confirmedAtMs = now
            current = state
        }
    }

    private mutating func latch(_ reason: LinkError) {
        awaitingState = true
        error = reason
        errorGeneration = connectionGeneration
    }

    private mutating func receiveState(_ text: String, at now: Int) {
        let object: CarState
        switch StateParser.parse(text) {
        case .failure(.malformed(let why)):
            latch(.malformed(why))
            return
        case .failure(.unsupportedVersion(let v)):
            latch(.unsupportedVersion(v))
            return
        case .success(let parsed):
            object = parsed
        }

        if let current, current.object.bootID == object.bootID {
            let lastSeq = current.object.seq
            if object.seq < lastSeq {
                latch(.sequenceWentBackwards(from: lastSeq, to: object.seq))
                return
            }
            if object.seq == lastSeq {
                guard current.object == object else {
                    latch(.sequenceContentChanged)
                    return
                }
                error = nil
                awaitingState = false
                var confirmed = current
                confirmed.confirmedAtMs = now
                self.current = confirmed
                return
            }
        } else if current != nil {
            restartCount += 1
        }

        error = nil
        // Remember the last state that was not an outage, with the last moment
        // it was confirmed, for the STATE_DOWN and RESTARTING screens.
        if let previous = current, !previous.object.state.isOutage, previous.object.state != object.state {
            lastKnown = LastKnownState(object: previous.object, atMs: previous.confirmedAtMs)
        }
        current = AcceptedState(object: object, receivedAtMs: now, confirmedAtMs: now)
        awaitingState = false
    }
}
