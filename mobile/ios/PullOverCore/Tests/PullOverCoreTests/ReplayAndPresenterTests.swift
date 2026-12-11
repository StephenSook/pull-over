import Foundation
import Testing
@testable import PullOverCore

@Suite("Replay files")
struct ReplayTests {
    @Test func linesBecomeReplayStateObjects() throws {
        let text = """
        {"t_ms":0,\(Fixture.json(seq: 1).dropFirst())
        {"t_ms":1000,\(Fixture.json(seq: 2, state: "SIREN", pattern: "wail").dropFirst())

        """
        let lines = try ReplayFile.parse(text)
        #expect(lines.map(\.tMs) == [0, 1_000])
        for line in lines {
            #expect(!line.json.contains("t_ms"))
            let object = try StateParser.parse(line.json).get()
            // source is forced to REPLAY whatever the file says.
            #expect(object.source == .replay)
        }
    }

    @Test func badFilesAreRefused() {
        #expect(throws: ReplayFileError.empty) { try ReplayFile.parse("\n\n") }
        #expect(throws: ReplayFileError.notAnObject(line: 1)) { try ReplayFile.parse("nope") }
        #expect(throws: ReplayFileError.missingTime(line: 1)) { try ReplayFile.parse(Fixture.json(seq: 1)) }
        let backwards = "{\"t_ms\":500,\"v\":1}\n{\"t_ms\":100,\"v\":1}"
        #expect(throws: ReplayFileError.timeWentBackwards(line: 2)) { try ReplayFile.parse(backwards) }
    }

    @Test func timelineAddsHeartbeatsBetweenLines() throws {
        let lines = [ReplayLine(tMs: 0, json: "a"), ReplayLine(tMs: 1_100, json: "b")]
        let timeline = ReplayFile.timeline(lines, heartbeatMs: 250)
        #expect(timeline.map(\.tMs) == [0, 250, 500, 750, 1_000, 1_100])
        #expect(timeline.first?.item == .event(SSEEvent(type: "state", data: "a")))
        #expect(timeline.last?.item == .event(SSEEvent(type: "state", data: "b")))
        #expect(timeline.dropFirst().dropLast().allSatisfy { $0.item == .comment("replay") })
        // No gap in the timeline reaches the LINK LOST limit.
        let gaps = zip(timeline.dropFirst(), timeline).map { $0.tMs - $1.tMs }
        #expect(gaps.allSatisfy { $0 < LinkMonitor.silenceLimitMs })
    }
}

@Suite("Plain words on screen")
struct PresenterTests {
    private func displays() -> [LinkDisplay] {
        var all: [LinkDisplay] = [
            .idle, .connecting,
            .lost(LostInfo(lastHeardMs: nil, lastObject: nil, reconnecting: false)),
            .lost(LostInfo(lastHeardMs: 0, lastObject: CarState(seq: 1, bootID: "b", state: .siren), reconnecting: false)),
            .lost(LostInfo(lastHeardMs: 0, lastObject: nil, reconnecting: true)),
            .error(.malformed("x")), .error(.unsupportedVersion(nil)), .error(.unsupportedVersion(3)),
            .error(.sequenceWentBackwards(from: 3, to: 1)), .error(.httpStatus(404)), .error(.protocolFault("Not an event stream")),
        ]
        for state in WarningState.allCases {
            for pattern in SirenPattern.allCases {
                for trend in Trend.allCases {
                    for ref in ReferenceStatus.allCases {
                        for ai in AIStatus.allCases {
                            for side in PullOverSide.allCases {
                                let object = CarState(seq: 1, bootID: "b", state: state, pattern: pattern, trend: trend, ref: ref, ai: ai, side: side)
                                let lastKnown = LastKnownState(object: CarState(seq: 0, bootID: "b", state: .listening), atMs: 0)
                                all.append(.live(LiveInfo(object: object, receivedAtMs: 0, lastKnown: state.isOutage ? lastKnown : nil)))
                            }
                        }
                    }
                }
            }
        }
        return all
    }

    private func strings(_ text: ScreenText) -> [String] {
        [text.word, text.action ?? "", text.line, text.recall ?? "", text.reminder ?? "", text.accessibilityLabel]
            + text.notices + text.facts.flatMap { [$0.name, $0.value] }
    }

    @Test func noDashesOrCurlyQuotesAnywhere() {
        for display in displays() {
            let text = Presenter.screen(for: display, nowMs: 12_345)
            for string in strings(text) {
                #expect(!containsBanned(string), "banned character in \(string)")
            }
        }
        for source in StateSource.allCases {
            for placeholder in [false, true] {
                for chip in Presenter.sourceChips(source: source, placeholder: placeholder) {
                    #expect(!containsBanned(chip))
                }
            }
        }
        for fixed in [Presenter.advisoryLine, Presenter.advisoryLong, Presenter.placeholderLabel] {
            #expect(!containsBanned(fixed))
        }
    }

    /// The advisory line says what the app is, not what it is not: the
    /// words "safety system" appear nowhere on screen. The app is complete and
    /// never calls itself a prototype (App Store guideline 2.2); the long line
    /// tells the driver not to handle the phone.
    @Test func theAdvisoryLineIsAdvisoryOnly() {
        #expect(Presenter.advisoryLine == "Advisory only.")
        #expect(Presenter.advisoryLong == "Advisory only. Do not handle your phone while you drive.")
        for display in displays() {
            for string in strings(Presenter.screen(for: display, nowMs: 12_345)) {
                #expect(!string.lowercased().contains("safety system"), "\(string)")
                #expect(!string.lowercased().contains("prototype"), "\(string)")
            }
        }
        for fixed in [Presenter.advisoryLine, Presenter.advisoryLong] {
            #expect(!fixed.lowercased().contains("prototype"), "\(fixed)")
        }
    }

    @Test func everyScreenHasAWordAShapeAndALine() {
        for display in displays() {
            let text = Presenter.screen(for: display, nowMs: 12_345)
            #expect(!text.word.isEmpty)
            #expect(text.word == text.word.uppercased())
            #expect(!text.line.isEmpty)
            #expect(text.accessibilityLabel.hasPrefix(text.word))
            #expect(!text.accessibilityLabel.contains(".."))
        }
    }

    // The fixed strings from the shared design reference (web/DESIGN.md
    // section 7). The dash and the phones use the same words.
    @Test func stateWordsAndLinesAreTheFixedOnes() {
        func screen(_ state: WarningState, ageMs: Int = 64) -> ScreenText {
            Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: state, ageMs: ageMs), receivedAtMs: 0), nowMs: 0)
        }
        #expect(screen(.listening).word == "LISTENING")
        #expect(screen(.listening).line == "No siren warning.")
        #expect(screen(.clearing).word == "CLEARING")
        #expect(screen(.clearing).line == "Siren fading. Keep looking.")
        #expect(screen(.inconclusive).word == "NOT SURE")
        #expect(screen(.inconclusive).line == "The sound is not clear. Look around.")
        #expect(screen(.noSound).word == "NO SOUND")
        #expect(screen(.noSound).line == "The mic hears nothing. No warnings now.")
        #expect(screen(.held, ageMs: 8_400).word == "HELD")
        #expect(screen(.held, ageMs: 8_400).line == "The listener is not answering. Last sound 8.4 s ago.")
        #expect(screen(.restarting).word == "RESTARTING")
        #expect(screen(.restarting).line == "The listener is coming back.")
        #expect(screen(.stateDown).word == "STATE SERVICE DOWN")
        #expect(screen(.stateDown).line == "No warnings on this screen now.")
        #expect(Presenter.screen(for: .connecting, nowMs: 0).word == "CONNECTING")
        #expect(Presenter.screen(for: .connecting, nowMs: 0).line == "Looking for the car.")
        #expect(Presenter.screen(for: .error(.malformed("x")), nowMs: 0).line == "Bad data from the car. This screen can not warn you now.")
    }

    @Test func tonesAndShapesMatchTheDesignTable() {
        let expected: [WarningState: (Tone, StateShape)] = [
            .listening: (.calm, .ring), .siren: (.alert, .arrowRight), .clearing: (.caution, .fade),
            .inconclusive: (.caution, .diamond), .noSound: (.fault, .mute), .held: (.fault, .hold),
            .restarting: (.fault, .restart), .stateDown: (.fault, .down),
        ]
        for state in WarningState.allCases {
            let text = Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: state), receivedAtMs: 0), nowMs: 0)
            #expect(text.tone == expected[state]?.0)
            #expect(text.shape == expected[state]?.1)
            #expect(text.isAlert == (state == .siren))
        }
        let lost = Presenter.screen(for: .lost(LostInfo(lastHeardMs: 0, lastObject: nil, reconnecting: false)), nowMs: 0)
        let error = Presenter.screen(for: .error(.malformed("x")), nowMs: 0)
        let connecting = Presenter.screen(for: .connecting, nowMs: 0)
        #expect([lost.tone, error.tone, connecting.tone] == [.link, .link, .link])
        #expect([lost.shape, error.shape, connecting.shape] == [.unlink, .error, .dots])
        #expect(StateShape.allCases.count == 12)
    }

    @Test func sirenSaysWhichWayToPullOver() {
        let right = Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: .siren, side: .right), receivedAtMs: 0), nowMs: 0)
        let left = Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: .siren, side: .left), receivedAtMs: 0), nowMs: 0)
        #expect(right.word == "SIREN")
        #expect(right.action == "PULL OVER RIGHT")
        #expect(left.action == "PULL OVER LEFT")
        // The arrow is the pull-over side, never the siren's bearing.
        #expect(right.shape == .arrowRight)
        #expect(left.shape == .arrowLeft)
        #expect(right.tone == .alert)
        // The same words as the dash (web/shared/view.ts): nothing measures
        // distance, so the line never says the vehicle is near.
        #expect(right.line == "Siren detected.")
        #expect(right.accessibilityLabel == "SIREN. PULL OVER RIGHT. Siren detected.")
    }

    @Test func trendOnlyWhenMeasuredAndAgeAlwaysShown() {
        for trend in Trend.allCases {
            let text = Presenter.liveScreen(
                LiveInfo(object: CarState(seq: 1, bootID: "b", state: .siren, ageMs: 64, pattern: .yelp, trend: trend), receivedAtMs: 0), nowMs: 0
            )
            #expect(text.facts.first == ScreenFact("Sound age", "64 ms"))
            if trend == .unknown {
                #expect(text.line == "Yelp.")
            } else {
                #expect(text.line == "Yelp. \(Presenter.trendWord(trend)).")
            }
        }
        #expect(Presenter.trendWord(.closer) == "Getting closer")
        #expect(Presenter.trendWord(.unknown).isEmpty)
    }

    @Test func aiOfflineAndRefLostAreNoticesNotStates() {
        let plain = Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: .listening), receivedAtMs: 0), nowMs: 0)
        let degraded = Presenter.liveScreen(
            LiveInfo(object: CarState(seq: 1, bootID: "b", state: .listening, ref: .lost, ai: .offline), receivedAtMs: 0), nowMs: 0
        )
        #expect(plain.notices.isEmpty)
        // With the AI helper stopped, a filmed run showed a siren under music
        // raising no warning, so the notice promises only what is true: the
        // audio detector runs. It never says warnings still work.
        // The exact words of the web dash (web/shared/view.ts) and Android.
        #expect(degraded.notices == ["AI check offline. The audio detector runs without it", "Stereo reference lost. Using unfiltered input"])
        #expect(!Presenter.refLostNotice.lowercased().contains("raw mic"))
        #expect(!Presenter.aiOfflineNotice.lowercased().contains("warnings still work"))
        // The word, shape and tone do not change.
        #expect(degraded.word == plain.word)
        #expect(degraded.shape == plain.shape)
        #expect(degraded.tone == plain.tone)
        #expect(degraded.facts == [ScreenFact("Sound age", "64 ms"), ScreenFact("AI check", "OFFLINE"), ScreenFact("Stereo ref", "LOST")])
    }

    @Test func sourceLabels() {
        #expect(Presenter.sourceLabel(.live) == nil)
        #expect(Presenter.sourceLabel(nil) == nil)
        #expect(Presenter.sourceLabel(.replay) == "REPLAY")
        #expect(Presenter.sourceLabel(.mixed) == "MIXED")
        #expect(Presenter.sourceChips(source: .live).isEmpty)
        #expect(Presenter.sourceChips(source: nil).isEmpty)
        #expect(Presenter.sourceChips(source: .replay) == ["REPLAY"])
        #expect(Presenter.sourceChips(source: .mixed) == ["MIXED, song mixed in software"])
        // NONE: no input is selected. The web dash says "No input" too.
        #expect(StateSource(rawValue: "NONE") == .noInput)
        #expect(Presenter.sourceLabel(.noInput) == "No input")
        #expect(Presenter.sourceChips(source: .noInput) == ["No input"])
        #expect(SirenEpisodeRecord.storedSourceLabel("NONE") == "No input")
        // VoiceOver: a missing input is not a replay, so it is not "not live data".
        #expect(Presenter.spokenChips(["No input"]) == "No input.")
        #expect(Presenter.spokenChips(["REPLAY", "Recorded QNX run"]) == "REPLAY. Recorded QNX run. Not live data.")
        #expect(Presenter.spokenChips(["MIXED, song mixed in software"]) == "MIXED, song mixed in software. Not live data.")
        #expect(Presenter.sourceChips(source: .replay, placeholder: true) == ["REPLAY", "PLACEHOLDER, not a QNX run"])
    }

    @Test func everyStateHasItsOwnShape() {
        var shapes: Set<StateShape> = []
        for state in WarningState.allCases {
            shapes.insert(Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: state), receivedAtMs: 0), nowMs: 0).shape)
        }
        #expect(shapes.count == WarningState.allCases.count)
        let lost = Presenter.screen(for: .lost(LostInfo(lastHeardMs: 0, lastObject: nil, reconnecting: false)), nowMs: 0).shape
        let error = Presenter.screen(for: .error(.malformed("x")), nowMs: 0).shape
        #expect(!shapes.contains(lost))
        #expect(!shapes.contains(error))
        #expect(lost != error)
    }

    @Test func durations() {
        #expect(Presenter.duration(ms: 64) == "64 ms")
        #expect(Presenter.duration(ms: 590) == "590 ms")
        #expect(Presenter.duration(ms: 1_234) == "1.2 s")
        #expect(Presenter.duration(ms: 8_400) == "8.4 s")
        #expect(Presenter.duration(ms: 9_960) == "10.0 s")
        #expect(Presenter.duration(ms: 42_900) == "42 s")
        #expect(Presenter.duration(ms: 125_000) == "2 min 5 s")
        #expect(Presenter.duration(ms: -5) == "0 ms")
    }

    @Test func oneFlashASecondIsUnderTheLimit() {
        #expect(1_000 / Presenter.alertStepMs <= Presenter.maxFlashesPerSecond)
        #expect(Presenter.alertStepMs == 1_000)
    }
}
