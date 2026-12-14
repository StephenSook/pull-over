import Foundation
import Testing
@testable import PullOverCore

@Suite("Link rules: LINK LOST, LINK ERROR, seq and boot_id")
struct LinkMonitorTests {
    /// A monitor that has started at t=0 and opened a connection.
    private func opened() -> LinkMonitor {
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        monitor.handle(.connectionOpened, atMs: 10)
        return monitor
    }

    // MARK: LINK LOST timer

    @Test func reconnectKeepsTheSirenUntilANewStateAndSignalsLossOnce() {
        var monitor = opened()
        var alerts = DriveAlerts()
        let lost = LinkDisplay.lost(LostInfo(lastHeardMs: nil, lastObject: nil, reconnecting: false))
        #expect(!alerts.observe(lost).playLinkLost)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "SIREN")), atMs: 100)
        #expect(!alerts.observe(monitor.display(atMs: 100)).clearSiren)
        monitor.handle(.connectionClosed("offline"), atMs: 200)
        #expect(!alerts.observe(monitor.display(atMs: 200)).clearSiren)
        let loss = alerts.observe(monitor.display(atMs: 1_600))
        #expect(loss.playLinkLost)
        #expect(!loss.clearSiren)
        #expect(!alerts.observe(.error(.httpStatus(503))).playLinkLost)
        monitor.handle(.connectionOpened, atMs: 1_700)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 2)), atMs: 1_800)
        let listening = monitor.display(atMs: 1_800)
        #expect(alerts.observe(listening).clearSiren)
        #expect(!alerts.observe(listening).clearSiren)
        _ = alerts.observe(.connecting)
        #expect(alerts.observe(lost).playLinkLost)
    }

    @Test func idleUntilStarted() {
        #expect(LinkMonitor().display(atMs: 5_000) == .idle)
    }

    @Test func connectingThenLostWhenNothingArrives() {
        var monitor = LinkMonitor()
        monitor.start(atMs: 1_000)
        #expect(monitor.display(atMs: 1_000) == .connecting)
        #expect(monitor.display(atMs: 2_499) == .connecting)
        // Nothing was ever heard: the silence is counted from the start of the drive.
        #expect(monitor.display(atMs: 2_500) == .lost(LostInfo(lastHeardMs: nil, lastObject: nil, reconnecting: false, silentSinceMs: 1_000)))
    }

    @Test func lostAtExactly1500MsOfSilence() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1)), atMs: 100)
        #expect(monitor.display(atMs: 1_599).liveObject?.state == .listening)
        guard case .lost(let info) = monitor.display(atMs: 1_600) else {
            Issue.record("not lost at 1,500 ms of silence")
            return
        }
        #expect(info.lastHeardMs == 100)
    }

    @Test func heartbeatsKeepTheLinkLive() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1)), atMs: 100)
        var t = 100
        for _ in 0..<20 {
            t += 500
            monitor.handle(Fixture.heartbeat, atMs: t)
            #expect(monitor.display(atMs: t + 999).liveObject?.seq == 1)
        }
        // A heartbeat event with data also counts, and is not parsed as state.
        monitor.handle(.item(.event(SSEEvent(type: "heartbeat", data: "{\"not\":\"state\"}"))), atMs: t + 1_400)
        #expect(monitor.display(atMs: t + 2_800).liveObject?.seq == 1)
        #expect(monitor.display(atMs: t + 2_900).liveObject == nil)
    }

    @Test func lostLinkComesBackOnTheSameConnection() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "SIREN", pattern: "wail")), atMs: 100)
        #expect(monitor.display(atMs: 2_000).isLiveSiren == false)
        // The stream resumes on the same TCP connection: order is kept, so a
        // heartbeat confirms the state.
        monitor.handle(Fixture.heartbeat, atMs: 2_100)
        #expect(monitor.display(atMs: 2_100).isLiveSiren)
    }

    // MARK: No stale clear

    @Test func detailsUseTheCurrentDisplayAfterDisconnect() throws {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1)), atMs: 100)
        monitor.handle(.connectionClosed("offline"), atMs: 200)
        #expect(monitor.current?.object.state == .listening)
        for time in [200, 1_600] {
            #expect(monitor.display(atMs: time).liveObject == nil)
        }
        // The sheet is in the app target. Check which of the two values it reads.
        let view = try String(contentsOf: Fixture.iosRoot.appending(path: "PullOver/Views/LiveView.swift"), encoding: .utf8)
        #expect(view.contains("if let object = session.display.liveObject"))
        #expect(view.contains("NoticeBox(heading: session.screen.word)"))
    }

    @Test func lostNeverShowsAStaleClear() {
        // Every state but SIREN and CLEARING: nothing of it may stay on screen.
        for clear in ["LISTENING", "INCONCLUSIVE", "NO_SOUND", "HELD"] {
            var monitor = opened()
            monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: clear)), atMs: 100)
            let display = monitor.display(atMs: 4_100)
            guard case .lost = display else {
                Issue.record("not lost")
                continue
            }
            #expect(display.liveObject == nil)
            let text = Presenter.screen(for: display, nowMs: 4_100)
            #expect(text.word == "LINK LOST")
            #expect(text.tone == .link)
            #expect(text.recall == nil)
            let all = ([text.word, text.line, text.recall ?? "", text.accessibilityLabel] + text.notices).joined(separator: " ")
            #expect(!all.localizedCaseInsensitiveContains("listening"))
            #expect(!all.localizedCaseInsensitiveContains("clear"))
            #expect(!all.localizedCaseInsensitiveContains("no siren"))
            #expect(text.line == "No data for 4.0 s. This screen can not warn you now.")
            #expect(text.reminder == "Watch the dash")
        }
    }

    @Test func lostAfterASirenOrClearingNamesItWithItsAge() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "SIREN", pattern: "yelp")), atMs: 100)
        let text = Presenter.screen(for: monitor.display(atMs: 3_100), nowMs: 3_100)
        #expect(text.word == "LINK LOST")
        #expect(text.line == "No data for 3.0 s. This screen can not warn you now.")
        #expect(text.recall == "Last heard: SIREN, 3.0 s ago.")
        #expect(!text.isAlert)

        // CLEARING is a fading siren, not a clear: the design reference lets
        // a link screen recall it, with its age.
        var other = opened()
        other.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "CLEARING")), atMs: 100)
        #expect(Presenter.screen(for: other.display(atMs: 2_100), nowMs: 2_100).recall == "Last heard: CLEARING, 2.0 s ago.")
    }

    @Test func lostBeforeAnythingWasHeardCountsFromTheStart() {
        var monitor = LinkMonitor()
        monitor.start(atMs: 1_000)
        let text = Presenter.screen(for: monitor.display(atMs: 3_500), nowMs: 3_500)
        #expect(text.word == "LINK LOST")
        #expect(text.line == "No data for 2.5 s. This screen can not warn you now.")
        #expect(text.recall == nil)
    }

    @Test func aClosedConnectionNeedsAFreshState() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 7)), atMs: 100)
        monitor.handle(.connectionClosed("reset"), atMs: 200)
        #expect(monitor.display(atMs: 200).liveObject == nil)

        monitor.handle(.connectionOpened, atMs: 700)
        monitor.handle(Fixture.heartbeat, atMs: 750)
        // Heartbeats alone on a new connection do not bring back the old state.
        #expect(monitor.display(atMs: 760) == .connecting)

        // The bridge re-sends its latest object (same seq): that confirms it.
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 7)), atMs: 800)
        #expect(monitor.display(atMs: 800).liveObject?.seq == 7)
    }

    // MARK: LINK ERROR

    @Test func malformedJSONIsALinkError() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1)), atMs: 100)
        monitor.handle(Fixture.stateItem("{\"v\":1,\"seq\":"), atMs: 200)
        #expect(monitor.display(atMs: 200) == .error(.malformed("not a JSON object")))
    }

    @Test func anUnknownVersionIsALinkError() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(v: "2", seq: 1)), atMs: 100)
        #expect(monitor.display(atMs: 100) == .error(.unsupportedVersion(2)))
        let versionError = Presenter.screen(for: monitor.display(atMs: 100), nowMs: 100)
        #expect(versionError.word == "LINK ERROR")
        #expect(versionError.line == "Bad data from the car. This screen can not warn you now.")
        #expect(versionError.facts == [ScreenFact("Error", "Unknown protocol version 2")])
    }

    @Test func aLinkErrorHoldsUntilAValidStateOnANewConnection() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem("garbage"), atMs: 100)
        // A valid object on the same connection does not clear it.
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 2)), atMs: 200)
        #expect(monitor.display(atMs: 200) == .error(.malformed("not a JSON object")))
        // Silence does not turn an error into a calmer state either.
        #expect(monitor.display(atMs: 9_000) == .error(.malformed("not a JSON object")))
        monitor.handle(.connectionClosed("client closed after error"), atMs: 300)
        monitor.handle(.connectionOpened, atMs: 900)
        #expect(monitor.display(atMs: 900) == .error(.malformed("not a JSON object")))
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 3)), atMs: 950)
        #expect(monitor.display(atMs: 950).liveObject?.seq == 3)
    }

    @Test func httpErrorsAndFaultsAreLinkErrors() {
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        monitor.handle(.httpStatus(404), atMs: 50)
        #expect(monitor.display(atMs: 50) == .error(.httpStatus(404)))
        var other = LinkMonitor()
        other.start(atMs: 0)
        other.handle(.protocolFault("Not an event stream"), atMs: 50)
        #expect(other.display(atMs: 50) == .error(.protocolFault("Not an event stream")))
    }

    // MARK: seq and boot_id

    @Test func seqGoingBackwardsOnTheSameBootIsALinkError() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 10)), atMs: 100)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 11)), atMs: 200)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 9)), atMs: 300)
        #expect(monitor.display(atMs: 300) == .error(.sequenceWentBackwards(from: 11, to: 9)))
    }

    @Test func aNewBootIDAllowsALowerSeqAndCountsARestart() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 500, boot: "aaaa")), atMs: 100)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, boot: "bbbb", state: "RESTARTING")), atMs: 200)
        #expect(monitor.display(atMs: 200).liveObject?.bootID == "bbbb")
        #expect(monitor.restartCount == 1)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 2, boot: "bbbb")), atMs: 300)
        #expect(monitor.display(atMs: 300).liveObject?.seq == 2)
    }

    @Test func forwardGapsAreAcceptedAndDuplicatesChangeNothing() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1)), atMs: 100)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 5, state: "SIREN")), atMs: 200)
        #expect(monitor.display(atMs: 200).isLiveSiren)
        // The identical frame confirms the existing SIREN.
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 5, state: "SIREN")), atMs: 300)
        #expect(monitor.display(atMs: 300).isLiveSiren)
        #expect(monitor.current?.receivedAtMs == 200)
        #expect(monitor.current?.confirmedAtMs == 300)
    }

    // MARK: STATE_DOWN and RESTARTING

    @Test func stateDownShowsTheLastKnownStateWithItsAge() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "SIREN", pattern: "wail")), atMs: 100)
        monitor.handle(Fixture.heartbeat, atMs: 600)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 2, state: "STATE_DOWN")), atMs: 900)
        guard case .live(let info) = monitor.display(atMs: 1_000) else {
            Issue.record("not live")
            return
        }
        #expect(info.object.state == .stateDown)
        #expect(info.lastKnown?.object.state == .siren)
        #expect(info.lastKnown?.atMs == 600)
        let text = Presenter.liveScreen(info, nowMs: 4_600)
        #expect(text.word == "STATE SERVICE DOWN")
        #expect(text.line == "No warnings on this screen now.")
        #expect(text.recall == "Last state: SIREN, 4.0 s ago.")
        // Still live: heartbeats keep it so.
        monitor.handle(Fixture.heartbeat, atMs: 1_200)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 3, state: "RESTARTING")), atMs: 1_300)
        guard case .live(let restarting) = monitor.display(atMs: 1_300) else {
            Issue.record("not live")
            return
        }
        // RESTARTING after STATE_DOWN keeps the last real state.
        #expect(restarting.lastKnown?.object.state == .siren)
        #expect(Presenter.liveScreen(restarting, nowMs: 1_300).word == "RESTARTING")
        #expect(Presenter.liveScreen(restarting, nowMs: 1_300).line == "The listener is coming back.")
    }

    @Test func stateDownAsTheFirstStateSaysThereIsNoEarlierState() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "STATE_DOWN")), atMs: 100)
        guard case .live(let info) = monitor.display(atMs: 100) else {
            Issue.record("not live")
            return
        }
        #expect(info.lastKnown == nil)
        #expect(Presenter.liveScreen(info, nowMs: 100).recall == "Last state not known.")
    }

    @Test func otherStatesCarryNoLastKnown() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "SIREN")), atMs: 100)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 2, state: "CLEARING")), atMs: 200)
        guard case .live(let info) = monitor.display(atMs: 200) else {
            Issue.record("not live")
            return
        }
        #expect(info.lastKnown == nil)
    }

    @Test func stopReturnsToIdle() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1)), atMs: 100)
        monitor.stop()
        #expect(monitor.display(atMs: 200) == .idle)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 2)), atMs: 300)
        #expect(monitor.display(atMs: 300) == .idle)
    }
}
