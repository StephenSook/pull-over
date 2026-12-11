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
    /// LIVE, REPLAY or MIXED.
    var source: String
    /// True when the link stayed live from start to end.
    var linkStayedLive: Bool
    /// SirenEpisodeRecord.EndReason storage value.
    var endReason: String

    init(_ record: SirenEpisodeRecord) {
        startedAt = record.startedAt
        durationMs = record.durationMs
        pattern = record.pattern.rawValue
        source = record.source.rawValue
        linkStayedLive = record.linkStayedLive
        endReason = record.endReason.storageValue
    }
}
