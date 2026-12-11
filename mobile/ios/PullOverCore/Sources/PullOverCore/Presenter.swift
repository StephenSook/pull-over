import Foundation

// The words, shape and tone for every display, following the shared design
// reference (web/DESIGN.md sections 1.2, 5 and 7; working copy web/shared/view.ts).
// State words and lines are fixed across the dash and the phones. Kept in the
// core so tests can check the rules: no stale clear on LINK LOST, the source
// label on non-live data, trend only when measured, and no dashes or curly
// quotes in any string.

/// The five tones of the warning screen. A tone never stands alone: every
/// screen also has a word and a shape.
public enum Tone: String, Sendable, Codable, CaseIterable {
    case calm, alert, caution, fault, link
}

/// The twelve state shapes, drawn on a 100 grid. Raw values match the dash.
public enum StateShape: String, Sendable, Codable, CaseIterable {
    case ring
    case arrowRight = "arrow-right"
    case arrowLeft = "arrow-left"
    case fade
    case diamond
    case mute
    case hold
    case restart
    case down
    case unlink
    case error
    case dots
}

public struct ScreenFact: Sendable, Equatable, Hashable {
    public var name: String
    public var value: String

    public init(_ name: String, _ value: String) {
        self.name = name
        self.value = value
    }
}

public struct ScreenText: Sendable, Equatable {
    /// Changes when the screen means something new. Used for announcements.
    public var key: String
    public var tone: Tone
    public var shape: StateShape
    /// The state word, always upper case.
    public var word: String
    /// The one thing to do, for SIREN only.
    public var action: String?
    public var line: String
    /// An older state, always with its age.
    public var recall: String?
    /// "AI check offline. The audio detector runs without it" and the stereo reference notice.
    public var notices: [String]
    /// Sound age, AI check, Stereo ref.
    public var facts: [ScreenFact]
    /// "Watch the dash" on screens where this phone can not warn.
    public var reminder: String?
    public var isAlert: Bool
    /// One sentence for VoiceOver when the screen changes meaning.
    public var accessibilityLabel: String
}

public enum Presenter {
    public static let watchTheDash = "Watch the dash"
    public static let aiOfflineNotice = "AI check offline. The audio detector runs without it"
    public static let refLostNotice = "Stereo reference lost. Using unfiltered input"
    public static let placeholderLabel = "PLACEHOLDER, not a QNX run"
    public static let mixedSuffix = "song mixed in software"
    /// Source NONE: no input is selected. The same words as the dash.
    public static let noInputLabel = "No input"
    public static let canNotWarn = "This screen can not warn you now."
    /// The short line on every warning screen. The app is complete; it never
    /// calls itself a prototype or a demo (App Store guideline 2.2).
    public static let advisoryLine = "Advisory only."
    /// The longer line on the Live tab and in Settings.
    public static let advisoryLong = "Advisory only. Do not handle your phone while you drive."

    /// A replay shows how fresh the sound was as a word, never as a time:
    /// times on a recording were taken on QNX under QEMU, and in a public demo
    /// they would read as QNX timing. Late means more than two 64 ms block
    /// periods (the late-block rule in docs/PREREG.md), the same number as
    /// web/shared/blocks.ts. Live mode keeps the readings.
    public static let soundLateAfterMs = 128

    public static func soundWord(ageMs: Int) -> String {
        ageMs <= soundLateAfterMs ? "fresh" : "late"
    }

    /// The alert frame steps once per period: one flash a second, under the
    /// protocol limit of three.
    public static let alertStepMs = 1_000
    public static let maxFlashesPerSecond = 3

    public static func screen(
        for display: LinkDisplay, nowMs: Int, lastAccepted: AcceptedState? = nil, replay: Bool = false
    ) -> ScreenText {
        switch display {
        case .idle:
            return make(
                key: "IDLE", tone: .link, shape: .dots, word: "NOT DRIVING",
                line: "Start a drive to connect."
            )
        case .connecting:
            return make(
                key: "CONNECTING", tone: .link, shape: .dots, word: "CONNECTING",
                line: "Looking for the car."
            )
        case .lost(let info):
            let silence: String
            if let since = info.silentSinceMs {
                silence = "No data for \(duration(ms: nowMs - since))."
            } else {
                silence = "No data from the car."
            }
            var recall: String?
            // Only SIREN or CLEARING is named, and only with its age. A stale
            // LISTENING is never shown.
            if let last = info.lastObject, let heard = info.lastHeardMs, recallOnLinkScreen.contains(last.state) {
                recall = "Last heard: \(stateWord(last.state)), \(ago(ms: nowMs - heard))."
            }
            return make(
                key: "LINK_LOST", tone: .link, shape: .unlink, word: "LINK LOST",
                line: "\(silence) \(canNotWarn)", recall: recall,
                notices: info.reconnecting ? ["Reconnecting"] : [], reminder: watchTheDash
            )
        case .error(let error):
            let recall = lastAccepted.flatMap { last in
                guard recallOnLinkScreen.contains(last.object.state) else { return nil as String? }
                return "Last heard: \(stateWord(last.object.state)), \(ago(ms: nowMs - last.confirmedAtMs))."
            }
            return make(
                key: "LINK_ERROR", tone: .link, shape: .error, word: "LINK ERROR",
                line: "Bad data from the car. \(canNotWarn)", recall: recall,
                facts: [ScreenFact("Error", linkErrorReason(error))], reminder: watchTheDash
            )
        case .live(let info):
            return liveScreen(info, nowMs: nowMs, replay: replay)
        }
    }

    public static func liveScreen(_ info: LiveInfo, nowMs: Int, replay: Bool = false) -> ScreenText {
        let object = info.object
        var notices: [String] = []
        if object.ai == .offline { notices.append(aiOfflineNotice) }
        if object.ref == .lost { notices.append(refLostNotice) }
        let facts = liveFacts(object, replay: replay)

        switch object.state {
        case .siren:
            let extra = [patternWord(object.pattern), trendWord(object.trend)].filter { !$0.isEmpty }.joined(separator: ". ")
            return make(
                key: "SIREN:\(object.side.rawValue)", tone: .alert,
                shape: object.side == .left ? .arrowLeft : .arrowRight, word: "SIREN",
                action: sideInstruction(object.side),
                line: extra.isEmpty ? "Emergency vehicle near." : "\(extra).",
                notices: notices, facts: facts, isAlert: true
            )
        case .listening:
            return make(key: "LISTENING", tone: .calm, shape: .ring, word: "LISTENING", line: "No siren heard.", notices: notices, facts: facts)
        case .clearing:
            return make(key: "CLEARING", tone: .caution, shape: .fade, word: "CLEARING", line: "Siren fading. Keep looking.", notices: notices, facts: facts)
        case .inconclusive:
            return make(key: "INCONCLUSIVE", tone: .caution, shape: .diamond, word: "NOT SURE", line: "The sound is not clear. Look around.", notices: notices, facts: facts)
        case .noSound:
            return make(key: "NO_SOUND", tone: .fault, shape: .mute, word: "NO SOUND", line: "The mic hears nothing. No warnings now.", notices: notices, facts: facts)
        case .held:
            return make(
                key: "HELD", tone: .fault, shape: .hold, word: "HELD",
                line: replay
                    ? "The listener is not answering. Sound is \(soundWord(ageMs: object.ageMs))."
                    : "The listener is not answering. Last sound \(ago(ms: object.ageMs)).",
                notices: notices, facts: facts
            )
        case .restarting:
            return make(
                key: "RESTARTING", tone: .fault, shape: .restart, word: "RESTARTING",
                line: "The listener is coming back.", recall: lastKnownText(info.lastKnown, nowMs: nowMs, replay: replay),
                notices: notices, facts: facts
            )
        case .stateDown:
            return make(
                key: "STATE_DOWN", tone: .fault, shape: .down, word: "STATE SERVICE DOWN",
                line: "No warnings on this screen now.", recall: lastKnownText(info.lastKnown, nowMs: nowMs, replay: replay),
                notices: notices, facts: facts
            )
        }
    }

    /// The small row at the bottom of the warning screen. The sound age is
    /// never hidden; a replay says it as fresh or late.
    public static func liveFacts(_ object: CarState, replay: Bool = false) -> [ScreenFact] {
        [
            replay ? ScreenFact("Sound", soundWord(ageMs: object.ageMs)) : ScreenFact("Sound age", duration(ms: object.ageMs)),
            ScreenFact("AI check", object.ai.rawValue),
            ScreenFact("Stereo ref", object.ref.rawValue),
        ]
    }

    /// The raw facts from the car computer, for the Details sheet.
    public static func details(_ object: CarState, replay: Bool = false) -> [ScreenFact] {
        var out = [
            ScreenFact("State", object.state.rawValue),
            ScreenFact("In this state", replay ? "shown live only" : duration(ms: object.sinceMs)),
            ScreenFact("Side", object.side.rawValue),
            ScreenFact("Seq", String(object.seq)),
            ScreenFact("Boot", object.bootID),
            ScreenFact("Source", object.source.rawValue),
        ]
        out.append(ScreenFact("System", object.qnx))
        for (name, pid) in object.procs.sorted(by: { $0.key < $1.key }) {
            out.append(ScreenFact("pid \(name)", String(pid)))
        }
        return out
    }

    public static func sideInstruction(_ side: PullOverSide) -> String {
        "PULL OVER \(side.rawValue.uppercased())"
    }

    /// nil for LIVE. The short word for small places (lock screen, log rows).
    public static func sourceLabel(_ source: StateSource?) -> String? {
        switch source {
        case .replay: "REPLAY"
        case .mixed: "MIXED"
        case .noInput: noInputLabel
        case .live, nil: nil
        }
    }

    /// The source chips for the label row. REPLAY and MIXED are labelled on
    /// every screen that shows them; a placeholder replay says so too, and the
    /// bundled demo drive names where it was recorded.
    public static func sourceChips(
        source: StateSource?, placeholder: Bool = false, recalled: Bool = false, recordedRun: Bool = false
    ) -> [String] {
        var chips: [String] = []
        switch source {
        case .replay: chips.append("REPLAY")
        case .mixed: chips.append("MIXED, \(mixedSuffix)")
        case .noInput: chips.append(noInputLabel)
        case .live: if recalled && !placeholder { chips.append("LIVE") }
        case nil: break
        }
        if placeholder {
            chips.append(placeholderLabel)
        } else if recordedRun, source == .replay {
            chips.append(DemoDrive.chip)
        }
        return chips
    }

    /// What VoiceOver reads for a chip row. "Not live data." is added unless
    /// the only chip says no input is selected, which is live state, not a replay.
    public static func spokenChips(_ chips: [String]) -> String {
        let text = chips.joined(separator: ". ") + "."
        return chips.allSatisfy { $0 == noInputLabel } ? text : text + " Not live data."
    }

    public static func stateWord(_ state: WarningState) -> String {
        switch state {
        case .inconclusive: "NOT SURE"
        case .listening: "LISTENING"
        case .siren: "SIREN"
        case .clearing: "CLEARING"
        case .noSound: "NO SOUND"
        case .held: "HELD"
        case .restarting: "RESTARTING"
        case .stateDown: "STATE SERVICE DOWN"
        }
    }

    /// Empty for `none`.
    public static func patternWord(_ pattern: SirenPattern) -> String {
        switch pattern {
        case .wail: "Wail"
        case .yelp: "Yelp"
        case .hilo: "Hi-lo"
        case .none: ""
        }
    }

    /// Empty for `unknown`: a trend is shown only when it was measured.
    public static func trendWord(_ trend: Trend) -> String {
        switch trend {
        case .closer: "Getting closer"
        case .passing: "Passing"
        case .steady: "Steady"
        case .unknown: ""
        }
    }

    public static func lastKnownText(_ lastKnown: LastKnownState?, nowMs: Int, replay: Bool = false) -> String {
        guard let lastKnown else { return "Last state not known." }
        if replay { return "Last state: \(stateWord(lastKnown.object.state))." }
        return "Last state: \(stateWord(lastKnown.object.state)), \(ago(ms: nowMs - lastKnown.atMs))."
    }

    /// The sound line of the Live Activity: a word in a replay, a time live.
    public static func activityAge(_ object: CarState, replay: Bool = false) -> String? {
        replay ? "Sound: \(soundWord(ageMs: object.ageMs))" : "Sound age \(duration(ms: object.ageMs))"
    }

    public static func linkErrorReason(_ error: LinkError) -> String {
        switch error {
        case .malformed: "Data from the car made no sense"
        case .unsupportedVersion(let v):
            if let v { "Unknown protocol version \(v)" } else { "No protocol version" }
        case .sequenceWentBackwards: "Messages arrived out of order"
        case .sequenceContentChanged: "The same message number carried different data"
        case .httpStatus(let code): "Car computer answered HTTP \(code)"
        case .protocolFault(let reason): reason
        }
    }

    /// One format for every age: "590 ms", "8.4 s", "42 s", "2 min 5 s".
    public static func duration(ms: Int) -> String {
        let ms = max(0, ms)
        if ms < 1_000 { return "\(ms) ms" }
        if ms < 10_000 {
            let tenths = (ms + 50) / 100
            return "\(tenths / 10).\(tenths % 10) s"
        }
        if ms < 60_000 { return "\(ms / 1_000) s" }
        let seconds = ms / 1_000
        return "\(seconds / 60) min \(seconds % 60) s"
    }

    public static func ago(ms: Int) -> String {
        "\(duration(ms: ms)) ago"
    }

    // MARK: - Private

    /// The only states a link screen may recall.
    private static let recallOnLinkScreen: Set<WarningState> = [.siren, .clearing]

    private static func make(
        key: String, tone: Tone, shape: StateShape, word: String, action: String? = nil, line: String,
        recall: String? = nil, notices: [String] = [], facts: [ScreenFact] = [], reminder: String? = nil,
        isAlert: Bool = false
    ) -> ScreenText {
        var parts = [word]
        if let action { parts.append(action) }
        parts.append(line)
        if let recall { parts.append(recall) }
        parts.append(contentsOf: notices)
        if let reminder { parts.append(reminder) }
        let spoken = parts
            .map { $0.hasSuffix(".") ? String($0.dropLast()) : $0 }
            .joined(separator: ". ") + "."
        return ScreenText(
            key: key, tone: tone, shape: shape, word: word, action: action, line: line, recall: recall,
            notices: notices, facts: facts, reminder: reminder, isAlert: isAlert, accessibilityLabel: spoken
        )
    }
}
