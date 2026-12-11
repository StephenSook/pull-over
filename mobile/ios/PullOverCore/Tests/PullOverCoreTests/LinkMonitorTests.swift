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

    @Test func idleUntilStarted() {
        #expect(LinkMonitor().display(atMs: 5_000) == .idle)
    }

    @Test func connectingThenLostWhenNothingArrives() {
        var monitor = LinkMonitor()
        monitor.start(atMs: 1_000)
        #expect(monitor.display(atMs: 1_000) == .connecting)
        #expect(monitor.display(atMs: 2_499) == .connecting)
        #expect(monitor.display(atMs: 2_500) == .lost(LostInfo(lastHeardMs: nil, lastObject: nil, reconnecting: false)))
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

    @Test func lostNeverShowsAStaleClear() {
        for clear in ["LISTENING", "CLEARING"] {
            var monitor = opened()
            monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: clear)), atMs: 100)
            let display = monitor.display(atMs: 4_100)
            guard case .lost = display else {
                Issue.record("not lost")
                continue
            }
            #expect(display.liveObject == nil)
            let text = Presenter.screen(for: display, nowMs: 4_100)
            #expect(text.headline == "Link lost")
            let all = ([text.headline, text.detail ?? "", text.accessibilityLabel] + text.labels).joined(separator: " ")
            #expect(!all.localizedCaseInsensitiveContains("listening"))
            #expect(!all.localizedCaseInsensitiveContains("clear"))
            #expect(!all.localizedCaseInsensitiveContains("no siren"))
            #expect(text.detail == "Last heard 4.0 s ago")
        }
    }

    @Test func lostAfterASirenNamesTheSirenWithItsAge() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "SIREN", pattern: "yelp")), atMs: 100)
        let text = Presenter.screen(for: monitor.display(atMs: 3_100), nowMs: 3_100)
        #expect(text.headline == "Link lost")
        #expect(text.detail == "Last heard: siren, 3.0 s ago")
    }

    @Test func aClosedConnectionIsLostAtOnceAndNeedsAFreshState() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 7)), atMs: 100)
        monitor.handle(.connectionClosed("reset"), atMs: 200)
        #expect(monitor.display(atMs: 200).liveObject == nil)

        monitor.handle(.connectionOpened, atMs: 700)
        monitor.handle(Fixture.heartbeat, atMs: 750)
        // Heartbeats alone on a new connection do not bring back the old state.
        guard case .lost(let info) = monitor.display(atMs: 760) else {
            Issue.record("live without a fresh state")
            return
        }
        #expect(info.reconnecting)
        #expect(Presenter.screen(for: monitor.display(atMs: 760), nowMs: 760).detail == "Reconnecting")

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
        #expect(Presenter.screen(for: monitor.display(atMs: 100), nowMs: 100).detail == "Unknown protocol version 2")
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
        // Same seq, different body: treated as the same object, not a change.
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 5, state: "LISTENING")), atMs: 300)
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
        #expect(text.headline == "Warning system down")
        #expect(text.detail == "Last known: siren, 4.0 s ago")
        // Still live: heartbeats keep it so.
        monitor.handle(Fixture.heartbeat, atMs: 1_200)
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 3, state: "RESTARTING")), atMs: 1_300)
        guard case .live(let restarting) = monitor.display(atMs: 1_300) else {
            Issue.record("not live")
            return
        }
        // RESTARTING after STATE_DOWN keeps the last real state.
        #expect(restarting.lastKnown?.object.state == .siren)
        #expect(Presenter.liveScreen(restarting, nowMs: 1_300).headline == "Restarting")
    }

    @Test func stateDownAsTheFirstStateSaysThereIsNoEarlierState() {
        var monitor = opened()
        monitor.handle(Fixture.stateItem(Fixture.json(seq: 1, state: "STATE_DOWN")), atMs: 100)
        guard case .live(let info) = monitor.display(atMs: 100) else {
            Issue.record("not live")
            return
        }
        #expect(info.lastKnown == nil)
        #expect(Presenter.liveScreen(info, nowMs: 100).detail == "No earlier state")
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
