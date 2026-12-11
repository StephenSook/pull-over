import Foundation

// Plain words for every display. Kept in the core so tests can check the
// rules: no stale clear on LINK LOST, the source label on non-live data,
// trend only when measured, and no dashes or curly quotes in any string.

public enum Tone: String, Sendable, Codable, CaseIterable {
    case alert, calm, caution, muted, fault
}

public struct ScreenText: Sendable, Equatable {
    public var headline: String
    public var detail: String?
    /// SF Symbol name. Every state has its own shape, never colour alone.
    public var symbol: String
    public var tone: Tone
    /// Small honest labels (audio age, stereo ref, AI check, pattern, trend).
    public var labels: [String]
    public var accessibilityLabel: String
}

public enum Presenter {
    public static let watchTheDash = "Watch the dash"

    public static func screen(for display: LinkDisplay, nowMs: Int) -> ScreenText {
        switch display {
        case .idle:
            return ScreenText(
                headline: "Not driving", detail: "Start a drive to connect", symbol: "car",
                tone: .muted, labels: [], accessibilityLabel: "Not driving. Start a drive to connect."
            )
        case .connecting:
            return ScreenText(
                headline: "Connecting", detail: "Waiting for the car computer",
                symbol: "antenna.radiowaves.left.and.right", tone: .muted, labels: [],
                accessibilityLabel: "Connecting. Waiting for the car computer."
            )
        case .lost(let info):
            let detail: String
            if info.reconnecting {
                detail = "Reconnecting"
            } else if let heard = info.lastHeardMs {
                // Only a SIREN is named: a stale clear is never shown.
                if info.lastObject?.state == .siren {
                    detail = "Last heard: siren, \(ago(ms: nowMs - heard))"
                } else {
                    detail = "Last heard \(ago(ms: nowMs - heard))"
                }
            } else {
                detail = "Nothing heard yet"
            }
            return ScreenText(
                headline: "Link lost", detail: detail, symbol: "antenna.radiowaves.left.and.right.slash",
                tone: .muted, labels: [watchTheDash],
                accessibilityLabel: "Link lost. \(detail). \(watchTheDash)."
            )
        case .error(let error):
            let reason = linkErrorReason(error)
            return ScreenText(
                headline: "Link error", detail: reason, symbol: "exclamationmark.triangle",
                tone: .fault, labels: [watchTheDash],
                accessibilityLabel: "Link error. \(reason). \(watchTheDash)."
            )
        case .live(let info):
            return liveScreen(info, nowMs: nowMs)
        }
    }

    public static func liveScreen(_ info: LiveInfo, nowMs: Int) -> ScreenText {
        let object = info.object
        let labels = liveLabels(object)
        let headline: String
        var detail: String?
        let symbol: String
        let tone: Tone
        switch object.state {
        case .siren:
            headline = "Siren"
            detail = sideInstruction(object.side)
            symbol = "light.beacon.max.fill"
            tone = .alert
        case .listening:
            headline = "Listening"
            detail = "No siren heard"
            symbol = "ear"
            tone = .calm
        case .clearing:
            headline = "Clearing"
            detail = "Siren fading"
            symbol = "waveform.path.badge.minus"
            tone = .caution
        case .inconclusive:
            headline = "Not sure"
            detail = "Look around"
            symbol = "questionmark.circle"
            tone = .caution
        case .noSound:
            headline = "No sound"
            detail = "The microphone hears nothing"
            symbol = "mic.slash"
            tone = .caution
        case .held:
            headline = "Held"
            detail = "Held by the car computer"
            symbol = "pause.circle"
            tone = .caution
        case .restarting:
            headline = "Restarting"
            detail = lastKnownText(info.lastKnown, nowMs: nowMs)
            symbol = "arrow.clockwise.circle"
            tone = .fault
        case .stateDown:
            headline = "Warning system down"
            detail = lastKnownText(info.lastKnown, nowMs: nowMs)
            symbol = "exclamationmark.octagon"
            tone = .fault
        }
        let spoken = [headline, detail].compactMap { $0 }.joined(separator: ". ")
        return ScreenText(
            headline: headline, detail: detail, symbol: symbol, tone: tone, labels: labels,
            accessibilityLabel: spoken + "."
        )
    }

    public static func liveLabels(_ object: CarState) -> [String] {
        var labels = ["Audio age \(duration(ms: object.ageMs))"]
        if object.pattern != .none { labels.append("\(patternWord(object.pattern)) pattern") }
        if object.trend != .unknown { labels.append("Trend: \(object.trend.rawValue)") }
        labels.append(refText(object.ref))
        labels.append(aiText(object.ai))
        return labels
    }

    public static func sideInstruction(_ side: PullOverSide) -> String {
        "Pull over \(side.rawValue)"
    }

    /// nil for LIVE. REPLAY and MIXED are labelled on every screen that shows them.
    public static func sourceLabel(_ source: StateSource?) -> String? {
        switch source {
        case .replay: "REPLAY"
        case .mixed: "MIXED"
        case .live, nil: nil
        }
    }

    public static func stateWord(_ state: WarningState) -> String {
        switch state {
        case .inconclusive: "Not sure"
        case .listening: "Listening"
        case .siren: "Siren"
        case .clearing: "Clearing"
        case .noSound: "No sound"
        case .held: "Held"
        case .restarting: "Restarting"
        case .stateDown: "Warning system down"
        }
    }

    public static func patternWord(_ pattern: SirenPattern) -> String {
        switch pattern {
        case .wail: "Wail"
        case .yelp: "Yelp"
        case .hilo: "Hi lo"
        case .none: "None"
        }
    }

    public static func refText(_ ref: ReferenceStatus) -> String {
        switch ref {
        case .ok: "Stereo ref OK"
        case .lost: "Stereo ref lost: raw mic"
        case .none: "No stereo ref"
        }
    }

    public static func aiText(_ ai: AIStatus) -> String {
        switch ai {
        case .on: "AI check on"
        case .off: "AI check off"
        case .offline: "AI check offline, warnings still work"
        }
    }

    public static func lastKnownText(_ lastKnown: LastKnownState?, nowMs: Int) -> String {
        guard let lastKnown else { return "No earlier state" }
        return "Last known: \(stateWord(lastKnown.object.state).lowercased()), \(ago(ms: nowMs - lastKnown.atMs))"
    }

    public static func linkErrorReason(_ error: LinkError) -> String {
        switch error {
        case .malformed: "Data from the car made no sense"
        case .unsupportedVersion(let v):
            if let v { "Unknown protocol version \(v)" } else { "No protocol version" }
        case .sequenceWentBackwards: "Messages arrived out of order"
        case .httpStatus(let code): "Car computer answered HTTP \(code)"
        case .protocolFault(let reason): reason
        }
    }

    /// 64 ms, 1.2 s, 45 s, 3 min.
    public static func duration(ms: Int) -> String {
        let ms = max(0, ms)
        if ms < 1_000 { return "\(ms) ms" }
        if ms < 10_000 {
            let tenths = ms / 100
            return "\(tenths / 10).\(tenths % 10) s"
        }
        if ms < 120_000 { return "\(ms / 1_000) s" }
        return "\(ms / 60_000) min"
    }

    public static func ago(ms: Int) -> String {
        "\(duration(ms: ms)) ago"
    }
}
