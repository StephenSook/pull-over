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

    @Test func thePlaceholderFilePlaysThroughTheMonitorWithoutAnError() throws {
        let text = try String(contentsOf: Fixture.placeholderReplayURL, encoding: .utf8)
        let lines = try ReplayFile.parse(text)
        #expect(lines.count > 10)
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        monitor.handle(.connectionOpened, atMs: 0)
        var states: Set<WarningState> = []
        for entry in ReplayFile.timeline(lines) {
            monitor.handle(.item(entry.item), atMs: entry.tMs)
            let display = monitor.display(atMs: entry.tMs)
            guard case .live(let info) = display else {
                Issue.record("not live at \(entry.tMs): \(display)")
                return
            }
            #expect(info.object.source == .replay)
            #expect(info.object.bootID == "PLACEHOLDER")
            states.insert(info.object.state)
        }
        #expect(states.isSuperset(of: [.listening, .siren, .clearing]))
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

    @Test func noDashesOrCurlyQuotesAnywhere() {
        for display in displays() {
            let text = Presenter.screen(for: display, nowMs: 12_345)
            for string in [text.headline, text.detail ?? "", text.accessibilityLabel] + text.labels {
                #expect(!containsBanned(string), "banned character in \(string)")
            }
        }
        for source in StateSource.allCases {
            #expect(!containsBanned(Presenter.sourceLabel(source) ?? ""))
        }
    }

    @Test func sirenSaysWhichWayToPullOver() {
        let right = Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: .siren, side: .right), receivedAtMs: 0), nowMs: 0)
        let left = Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: .siren, side: .left), receivedAtMs: 0), nowMs: 0)
        #expect(right.headline == "Siren")
        #expect(right.detail == "Pull over right")
        #expect(left.detail == "Pull over left")
        #expect(right.tone == .alert)
        #expect(right.accessibilityLabel == "Siren. Pull over right.")
    }

    @Test func trendOnlyWhenMeasuredAndAgeAlwaysShown() {
        for trend in Trend.allCases {
            let labels = Presenter.liveLabels(CarState(seq: 1, bootID: "b", state: .siren, ageMs: 64, trend: trend))
            #expect(labels.first == "Audio age 64 ms")
            #expect(labels.contains { $0.hasPrefix("Trend") } == (trend != .unknown))
        }
    }

    @Test func aiOfflineUsesTheProtocolWording() {
        #expect(Presenter.aiText(.offline) == "AI check offline, warnings still work")
        #expect(Presenter.refText(.lost) == "Stereo ref lost: raw mic")
    }

    @Test func sourceLabels() {
        #expect(Presenter.sourceLabel(.live) == nil)
        #expect(Presenter.sourceLabel(nil) == nil)
        #expect(Presenter.sourceLabel(.replay) == "REPLAY")
        #expect(Presenter.sourceLabel(.mixed) == "MIXED")
    }

    @Test func everyStateHasItsOwnShape() {
        var symbols: Set<String> = []
        for state in WarningState.allCases {
            symbols.insert(Presenter.liveScreen(LiveInfo(object: CarState(seq: 1, bootID: "b", state: state), receivedAtMs: 0), nowMs: 0).symbol)
        }
        #expect(symbols.count == WarningState.allCases.count)
        let lost = Presenter.screen(for: .lost(LostInfo(lastHeardMs: 0, lastObject: nil, reconnecting: false)), nowMs: 0).symbol
        let error = Presenter.screen(for: .error(.malformed("x")), nowMs: 0).symbol
        #expect(!symbols.contains(lost))
        #expect(!symbols.contains(error))
    }

    @Test func durations() {
        #expect(Presenter.duration(ms: 64) == "64 ms")
        #expect(Presenter.duration(ms: 1_234) == "1.2 s")
        #expect(Presenter.duration(ms: 45_000) == "45 s")
        #expect(Presenter.duration(ms: 185_000) == "3 min")
        #expect(Presenter.duration(ms: -5) == "0 ms")
    }
}
