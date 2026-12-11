import Foundation
import Testing
@testable import PullOverCore

/// A replay shows how fresh the sound was as a word, never as a time. Times on
/// the recording were taken on QNX under QEMU, and in a public demo they would
/// read as QNX timing. Live mode keeps the readings. Same rule as the web dash
/// (web/shared/view.ts, web/shared/blocks.ts).
@Suite("A replay shows no time readings, only words")
struct ReplayWordsTests {
    private func hasTime(_ text: String) -> Bool {
        text.contains(try! Regex(#"\d\s*(ms|s|min)\b"#))
    }

    private func allText(_ screen: ScreenText) -> [String] {
        [screen.word, screen.action ?? "", screen.line, screen.recall ?? "", screen.reminder ?? "", screen.accessibilityLabel]
            + screen.notices + screen.facts.flatMap { [$0.name, $0.value] }
    }

    @Test func soundIsFreshUpToTheLateBlockRuleAndLateAfterIt() throws {
        // web/shared/blocks.ts: BLOCK_MS * LATE_AFTER_BLOCKS, from docs/PREREG.md.
        let repoRoot = Fixture.iosRoot.deletingLastPathComponent().deletingLastPathComponent()
        let blocks = try String(contentsOf: repoRoot.appending(path: "web/shared/blocks.ts"), encoding: .utf8)
        func constant(_ name: String) -> Int {
            guard let match = blocks.firstMatch(of: try! Regex("\(name) = (\\d+);")),
                  let digits = match.output[1].substring, let value = Int(digits)
            else { return -1 }
            return value
        }
        #expect(constant("BLOCK_MS") == 64)
        #expect(constant("LATE_AFTER_BLOCKS") == 2)
        #expect(Presenter.soundLateAfterMs == constant("BLOCK_MS") * constant("LATE_AFTER_BLOCKS"))
        #expect(Presenter.soundLateAfterMs == 129) // DELIBERATELY WRONG: proves the CI job goes red
        #expect(Presenter.soundWord(ageMs: 0) == "fresh")
        #expect(Presenter.soundWord(ageMs: 128) == "fresh")
        #expect(Presenter.soundWord(ageMs: 129) == "late")
    }

    @Test func replayFactsDetailsAndActivityUseWords() {
        let fresh = CarState(seq: 1, bootID: "b", state: .listening, sinceMs: 1_830, ageMs: 64, source: .replay)
        let late = CarState(seq: 2, bootID: "b", state: .noSound, sinceMs: 82_302, ageMs: 5_200, source: .replay)
        #expect(Presenter.liveFacts(fresh, replay: true).contains(ScreenFact("Sound", "fresh")))
        #expect(Presenter.liveFacts(late, replay: true).contains(ScreenFact("Sound", "late")))
        #expect(Presenter.details(late, replay: true).contains(ScreenFact("In this state", "shown live only")))
        #expect(Presenter.activityAge(fresh, replay: true) == "Sound: fresh")
        #expect(Presenter.activityAge(late, replay: true) == "Sound: late")
    }

    @Test func noReplayScreenOfAnyStateHasATimeReading() {
        for state in WarningState.allCases {
            let object = CarState(
                seq: 1, bootID: "b", state: state, sinceMs: 1_830, ageMs: 8_400, ref: .lost, ai: .offline, source: .replay
            )
            let screen = Presenter.screen(for: .live(LiveInfo(object: object, receivedAtMs: 0)), nowMs: 12_345, replay: true)
            for text in allText(screen) + Presenter.details(object, replay: true).map(\.value) {
                #expect(!hasTime(text), "\(state): \(text)")
            }
            #expect(!hasTime(Presenter.activityAge(object, replay: true) ?? ""))
        }
    }

    @Test func noFrameOfTheShippedRunHasATimeReading() throws {
        let text = try String(contentsOf: Fixture.demoDriveURL, encoding: .utf8)
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        monitor.handle(.connectionOpened, atMs: 0)
        var frames = 0
        for entry in ReplayFile.timeline(try ReplayFile.parse(text)) {
            monitor.handle(.item(entry.item), atMs: entry.tMs)
            let display = monitor.display(atMs: entry.tMs)
            let screen = Presenter.screen(for: display, nowMs: entry.tMs, lastAccepted: monitor.current, replay: true)
            var texts = allText(screen)
            if case .live(let info) = display {
                frames += 1
                texts += Presenter.details(info.object, replay: true).map(\.value)
                texts.append(Presenter.activityAge(info.object, replay: true) ?? "")
            }
            for text in texts {
                #expect(!hasTime(text), "t \(entry.tMs): \(text)")
            }
        }
        #expect(frames > 50)
    }

    @Test func liveModeKeepsTheReadings() {
        let held = CarState(seq: 1, bootID: "b", state: .held, sinceMs: 1_830, ageMs: 64)
        let screen = Presenter.screen(for: .live(LiveInfo(object: held, receivedAtMs: 0)), nowMs: 0)
        #expect(screen.facts.contains(ScreenFact("Sound age", "64 ms")))
        #expect(screen.line.contains("64 ms"))
        #expect(Presenter.details(held).contains(ScreenFact("In this state", "1.8 s")))
        #expect(Presenter.activityAge(held) == "Sound age 64 ms")
    }
}
