import ActivityKit
import Foundation

/// Shared by the app (which starts and updates the activity) and the Live
/// Activity extension (which draws it). Plain strings only, so the extension
/// needs no protocol code.
struct PullOverActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable, Sendable {
        /// "Siren", "Listening", "Link lost" ...
        var headline: String
        /// "Pull over right", "Last heard 3.0 s ago" ...
        var detail: String?
        /// SF Symbol name, one shape per state.
        var symbol: String
        /// Tone raw value: alert, calm, caution, muted, fault.
        var tone: String
        /// "REPLAY" or "MIXED" when the data is not live.
        var sourceLabel: String?
        /// "Audio age 64 ms" while the link is live.
        var ageText: String?
        /// "right" or "left" during a siren, for the arrow.
        var pullOverSide: String?
    }

    /// "Drive" or "Demo drive".
    var driveName: String
}
