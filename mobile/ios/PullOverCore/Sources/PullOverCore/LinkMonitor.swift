import Foundation

// The client rules from docs/STATE-PROTOCOL.md as a pure state machine.
// Time is passed in (monotonic milliseconds) so tests drive it directly.
//
// 1. No event or heartbeat for 1,500 ms: LINK LOST. Never keep showing the
//    last state as if live, and never show a stale clear.
// 2. Malformed JSON or an unknown `v`: LINK ERROR.
// 3. `seq` going backwards without a new `boot_id`: LINK ERROR.
// 4. STATE_DOWN and RESTARTING: the last known state only with its age.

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

public enum LinkError: Sendable, Equatable {
    case malformed(String)
    case unsupportedVersion(Int?)
    case sequenceWentBackwards(from: Int, to: Int)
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
    private var connectionUp = false
    private var connectionGeneration = 0
    private var awaitingState = true
    private var lastKnown: LastKnownState?
    private var error: LinkError?
    private var errorGeneration = 0
    private var bootID: String?
    private var lastSeq: Int?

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
            connectionUp = true
            connectionGeneration += 1
            awaitingState = true
        case .connectionClosed:
            connectionUp = false
            awaitingState = true
        case .httpStatus(let code):
            connectionUp = false
            awaitingState = true
            latch(.httpStatus(code))
        case .protocolFault(let reason):
            connectionUp = false
            awaitingState = true
            latch(.protocolFault(reason))
        case .item(let item):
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
        guard let current else {
            if silent {
                return .lost(LostInfo(lastHeardMs: lastHeardMs, lastObject: nil, reconnecting: false, silentSinceMs: heard))
            }
            return .connecting
        }
        if silent || !connectionUp || awaitingState {
            return .lost(LostInfo(
                lastHeardMs: lastHeardMs,
                lastObject: current.object,
                reconnecting: connectionUp && awaitingState && !silent,
                silentSinceMs: heard
            ))
        }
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

        // After an error, only a valid state on a newer connection clears it.
        if error != nil {
            guard connectionGeneration > errorGeneration else { return }
        }

        if let bootID, object.bootID == bootID, let lastSeq {
            if object.seq < lastSeq {
                latch(.sequenceWentBackwards(from: lastSeq, to: object.seq))
                return
            }
            if object.seq == lastSeq {
                // The same object again (for example the first event on a new
                // connection). It confirms the current state.
                error = nil
                awaitingState = false
                if var state = current {
                    state.confirmedAtMs = now
                    current = state
                }
                return
            }
        } else if bootID != nil {
            restartCount += 1
        }

        error = nil
        // Remember the last state that was not an outage, with the last moment
        // it was confirmed, for the STATE_DOWN and RESTARTING screens.
        if let previous = current, !previous.object.state.isOutage, previous.object.state != object.state {
            lastKnown = LastKnownState(object: previous.object, atMs: previous.confirmedAtMs)
        }
        bootID = object.bootID
        lastSeq = object.seq
        current = AcceptedState(object: object, receivedAtMs: now, confirmedAtMs: now)
        awaitingState = false
    }
}
