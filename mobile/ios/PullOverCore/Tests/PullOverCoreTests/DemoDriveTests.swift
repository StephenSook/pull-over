import CryptoKit
import Foundation
import Testing
@testable import PullOverCore

/// The demo drive is what App Review and judges see without a car, so it must
/// be the recorded QNX run, byte for byte, and say so on screen.
@Suite("The bundled demo drive")
struct DemoDriveTests {
    private func rawLines() throws -> [[String: Any]] {
        let text = try String(contentsOf: Fixture.demoDriveURL, encoding: .utf8)
        return try text.split(whereSeparator: \.isNewline).map { line in
            let object = try JSONSerialization.jsonObject(with: Data(line.utf8))
            return try #require(object as? [String: Any])
        }
    }

    @Test func theFileIsTheRecordedRunByteForByte() throws {
        let data = try Data(contentsOf: Fixture.demoDriveURL)
        let digest = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        // evidence/replays/wow-siren-under-music.jsonl at commit 7395026 (the
        // run on the held-state image, after the SIREN and CLEARING hold fix).
        #expect(DemoDrive.sha256 == "8c8c7ffda928bb7a9c09ae65ac9ba8464dbc540cc78727f6b9f266b928807649")
        #expect(digest == DemoDrive.sha256)
    }

    @Test func noPlaceholderReplayIsBundled() throws {
        let names = try FileManager.default.contentsOfDirectory(atPath: Fixture.appResourcesURL.path(percentEncoded: false))
        #expect(!names.contains { $0.uppercased().contains("PLACEHOLDER") })
        #expect(!DemoDrive.resourceName.uppercased().contains("PLACEHOLDER"))
        let text = try String(contentsOf: Fixture.demoDriveURL, encoding: .utf8)
        #expect(!text.contains("PLACEHOLDER"))
    }

    @Test func everyLineCameFromOneBootOfTheQNXCarComputer() throws {
        let lines = try rawLines()
        #expect(lines.count == 51)
        let boots = Set(lines.compactMap { $0["boot_id"] as? String })
        #expect(boots == ["dec6b780"])
        for line in lines {
            #expect((line["qnx"] as? String)?.hasPrefix("QNX ") == true)
            #expect(line["note"] == nil)
        }
    }

    @Test func theDateOnScreenIsTheDateInTheFile() throws {
        let first = try #require(try rawLines().first)
        let received = try #require(first["recv_utc"] as? String)
        #expect(received.hasPrefix("2026-12-11T04:07"))
        #expect(DemoDrive.facts.contains(ScreenFact("Recorded on", "Dec 11, 2026, 04:07 UTC")))
    }

    @Test func itPlaysAsAReplayWithASirenAndNoLinkFault() throws {
        let text = try String(contentsOf: Fixture.demoDriveURL, encoding: .utf8)
        let lines = try ReplayFile.parse(text)
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        monitor.handle(.connectionOpened, atMs: 0)
        var states: Set<WarningState> = []
        var firstSirenMs: Int?
        for entry in ReplayFile.timeline(lines) {
            monitor.handle(.item(entry.item), atMs: entry.tMs)
            let display = monitor.display(atMs: entry.tMs)
            guard case .live(let info) = display else {
                Issue.record("not live at \(entry.tMs): \(display)")
                return
            }
            #expect(info.object.source == .replay)
            states.insert(info.object.state)
            if info.object.state == .siren, firstSirenMs == nil { firstSirenMs = entry.tMs }
        }
        #expect(states.isSuperset(of: [.noSound, .listening, .siren, .clearing]))
        // The review notes and the screenshots say "about 12 seconds in".
        let siren = try #require(firstSirenMs)
        #expect((12_000...13_000).contains(siren))
        #expect(try #require(lines.last).tMs < 40_000)
    }

    /// The drive log of a demo never shows "Link live": a replay has no link
    /// to a car, and no frame of this recording may read LIVE.
    @Test func demoLogRowsShowNoLinkStatus() throws {
        let text = try String(contentsOf: Fixture.demoDriveURL, encoding: .utf8)
        var monitor = LinkMonitor()
        var tracker = EpisodeTracker()
        var records: [SirenEpisodeRecord] = []
        monitor.start(atMs: 0)
        monitor.handle(.connectionOpened, atMs: 0)
        var last: LinkDisplay?
        for entry in ReplayFile.timeline(try ReplayFile.parse(text)) {
            monitor.handle(.item(entry.item), atMs: entry.tMs)
            let display = monitor.display(atMs: entry.tMs)
            if display != last, let record = tracker.observe(display, atMs: entry.tMs, wallClock: Date()) {
                records.append(record)
            }
            last = display
        }
        if let record = tracker.finish(atMs: 40_000) { records.append(record) }
        #expect(records.count == 3)
        #expect(records.map(\.endReason) == [
            .stateChanged(.clearing), .stateChanged(.clearing), .stateChanged(.noSound),
        ])
        for record in records {
            #expect(record.storageSource == "REPLAY")
            #expect(!SirenEpisodeRecord.showsLinkStatus(record.storageSource))
            // No time reading from the recording in the log either.
            #expect(SirenEpisodeRecord.loggedLength(storedSource: record.storageSource, durationMs: record.durationMs) == "Replayed")
        }
        #expect(SirenEpisodeRecord.loggedLength(storedSource: "LIVE", durationMs: 8_250) == "8.3 s")
        #expect(SirenEpisodeRecord.showsLinkStatus("LIVE"))
        #expect(SirenEpisodeRecord.showsLinkStatus("MIXED"))
        #expect(!SirenEpisodeRecord.showsLinkStatus("PLACEHOLDER"))
    }

    @Test func theRecordedRunIsNamedBesideReplay() {
        #expect(Presenter.sourceChips(source: .replay, recordedRun: true) == ["REPLAY", "Recorded QNX run"])
        #expect(Presenter.sourceChips(source: .replay, placeholder: true, recordedRun: true) == ["REPLAY", Presenter.placeholderLabel])
        #expect(Presenter.sourceChips(source: .live, recordedRun: true).isEmpty)
        #expect(Presenter.sourceChips(source: .replay) == ["REPLAY"])
        let words = [DemoDrive.chip, DemoDrive.origin] + DemoDrive.facts.flatMap { [$0.name, $0.value] }
        for text in words {
            #expect(!containsBanned(text), "banned character in \(text)")
        }
        #expect(DemoDrive.chip == "Recorded QNX run")
        // Fact-sheet rules for this recording: never LIVE, never a live
        // microphone, and songs are always "generated".
        for text in words {
            #expect(!text.contains("LIVE"), "\(text)")
            #expect(!text.lowercased().contains("live microphone"), "\(text)")
            if text.lowercased().contains("song") { #expect(text.contains("generated"), "\(text)") }
        }
    }
}
