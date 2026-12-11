import ActivityKit
import Foundation

/// Shared by the app (which starts and updates the activity) and the Live
/// Activity extension (which draws it). Plain strings only, so the extension
/// needs no protocol code.
struct PullOverActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable, Sendable {
        /// The state word: "SIREN", "LISTENING", "LINK LOST" ...
        var word: String
        /// "PULL OVER RIGHT" during a siren, nil otherwise.
        var action: String?
        /// One short sentence: "No siren warning."
        var line: String
        /// StateShape raw value: ring, arrow-right, unlink ...
        var shape: String
        /// Tone raw value: calm, alert, caution, fault or link.
        var tone: String
        /// "REPLAY" or "MIXED" when the data is not live.
        var sourceLabel: String?
        /// The replay is hand-made placeholder data, not a QNX run.
        var isPlaceholder: Bool
        /// "Sound age 64 ms" while the link is live; "Sound: fresh" or
        /// "Sound: late" in a demo drive (a replay shows no time readings).
        var ageText: String?
        /// "Watch the dash" on screens where this phone can not warn.
        var reminder: String?
    }

    /// "Drive" or "Demo drive".
    var driveName: String
}
