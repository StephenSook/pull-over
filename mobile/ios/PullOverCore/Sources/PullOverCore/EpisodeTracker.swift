import Foundation

// Turns the sequence of displays into SIREN episodes for the drive log.
// An episode starts when a SIREN is shown on a live link and ends at the
// first display that is not a live SIREN. Times are as seen on this phone.

public struct SirenEpisodeRecord: Sendable, Equatable {
    public enum EndReason: Sendable, Equatable {
        /// The link stayed live and the car computer moved to another state.
        case stateChanged(WarningState)
        case linkLost
        case linkError
        case driveEnded

        public var storageValue: String {
            switch self {
            case .stateChanged(let state): "state:\(state.rawValue)"
            case .linkLost: "link_lost"
            case .linkError: "link_error"
            case .driveEnded: "drive_ended"
            }
        }

        public init?(storageValue: String) {
            switch storageValue {
            case "link_lost": self = .linkLost
            case "link_error": self = .linkError
            case "drive_ended": self = .driveEnded
            default:
                guard storageValue.hasPrefix("state:"),
                      let state = WarningState(rawValue: String(storageValue.dropFirst("state:".count)))
                else { return nil }
                self = .stateChanged(state)
            }
        }
    }

    public var startedAt: Date
    public var durationMs: Int
    public var pattern: SirenPattern
    public var source: StateSource
    public var isPlaceholder = false
    public var storageSource: String { isPlaceholder ? "PLACEHOLDER" : source.rawValue }

    /// Whether a log row shows the link status. A replay has no link to a
    /// car, so its rows never say "Link live".
    public static func showsLinkStatus(_ storedSource: String) -> Bool {
        storedSource != StateSource.replay.rawValue && storedSource != "PLACEHOLDER"
    }

    /// The log row's value beside the start time: how long the siren lasted,
    /// or "Replayed" for a replay, which shows no time readings.
    public static func loggedLength(storedSource: String, durationMs: Int) -> String {
        showsLinkStatus(storedSource) ? Presenter.duration(ms: durationMs) : "Replayed"
    }

    public static func storedSourceLabel(_ value: String) -> String? {
        if value == "PLACEHOLDER" { return Presenter.placeholderLabel }
        return Presenter.sourceLabel(StateSource(rawValue: value))
    }

    /// True when the link stayed live from the start to the end of the episode.
    public var linkStayedLive: Bool
    public var endReason: EndReason
}

public enum DriveLog {
    public static func save(_ write: () throws -> Void, rollback: () -> Void) -> String? {
        do {
            try write()
            return nil
        } catch {
            rollback()
            return "Could not save this change to the drive log."
        }
    }
}

public struct EpisodeTracker: Sendable {
    public struct Open: Sendable, Equatable {
        public var startedAtMs: Int
        public var startedAt: Date
        public var pattern: SirenPattern
        public var source: StateSource
    }

    public private(set) var open: Open?

    private let isPlaceholder: Bool

    public init(isPlaceholder: Bool = false) {
        self.isPlaceholder = isPlaceholder
    }

    /// Feed every display change. Returns the episode that this display closes, if any.
    public mutating func observe(_ display: LinkDisplay, atMs now: Int, wallClock: Date) -> SirenEpisodeRecord? {
        if case .live(let info) = display, info.object.state == .siren {
            let object = info.object
            if var episode = open {
                if episode.pattern == .none, object.pattern != .none {
                    episode.pattern = object.pattern
                }
                if episode.source == .live, object.source != .live {
                    episode.source = object.source
                }
                open = episode
            } else {
                open = Open(startedAtMs: now, startedAt: wallClock, pattern: object.pattern, source: object.source)
            }
            return nil
        }
        guard open != nil else { return nil }
        switch display {
        case .live(let info):
            return close(atMs: now, linkStayedLive: true, reason: .stateChanged(info.object.state))
        case .lost:
            return close(atMs: now, linkStayedLive: false, reason: .linkLost)
        case .error:
            return close(atMs: now, linkStayedLive: false, reason: .linkError)
        case .connecting:
            return close(atMs: now, linkStayedLive: false, reason: .linkLost)
        case .idle:
            return close(atMs: now, linkStayedLive: true, reason: .driveEnded)
        }
    }

    /// The drive ended while a SIREN was showing.
    public mutating func finish(atMs now: Int) -> SirenEpisodeRecord? {
        guard open != nil else { return nil }
        return close(atMs: now, linkStayedLive: true, reason: .driveEnded)
    }

    private mutating func close(atMs now: Int, linkStayedLive: Bool, reason: SirenEpisodeRecord.EndReason) -> SirenEpisodeRecord? {
        guard let episode = open else { return nil }
        open = nil
        return SirenEpisodeRecord(
            startedAt: episode.startedAt,
            durationMs: max(0, now - episode.startedAtMs),
            pattern: episode.pattern,
            source: episode.source,
            isPlaceholder: isPlaceholder,
            linkStayedLive: linkStayedLive,
            endReason: reason
        )
    }
}
