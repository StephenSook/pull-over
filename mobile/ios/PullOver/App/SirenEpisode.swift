import Foundation
import PullOverCore
import SwiftData

/// One SIREN episode in the drive log, stored on this phone only.
@Model
final class SirenEpisode {
    var startedAt: Date
    var durationMs: Int
    /// wail, yelp, hilo or none.
    var pattern: String
    /// LIVE, REPLAY, MIXED or PLACEHOLDER.
    var source: String
    /// True when the link stayed live from start to end.
    var linkStayedLive: Bool
    /// SirenEpisodeRecord.EndReason storage value.
    var endReason: String

    init(_ record: SirenEpisodeRecord) {
        startedAt = record.startedAt
        durationMs = record.durationMs
        pattern = record.pattern.rawValue
        source = record.storageSource
        linkStayedLive = record.linkStayedLive
        endReason = record.endReason.storageValue
    }

    #if DEBUG
    /// Sample rows for screenshots.
    init(startedAt: Date, durationMs: Int, pattern: String, source: String, linkStayedLive: Bool, endReason: String) {
        self.startedAt = startedAt
        self.durationMs = durationMs
        self.pattern = pattern
        self.source = source
        self.linkStayedLive = linkStayedLive
        self.endReason = endReason
    }
    #endif
}
