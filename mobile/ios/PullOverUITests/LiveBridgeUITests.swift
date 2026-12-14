import XCTest

/// The iPhone app against a running QNX bridge, in the Simulator on the Mac
/// that runs the QNX guest. Opt-in: it runs only with
/// TEST_RUNNER_PO_LIVE_BRIDGE=1 and TEST_RUNNER_PO_BRIDGE_ADDRESS=<host:port>,
/// so the normal test run skips it (and says so). It needs a live bridge, which
/// no CI machine has.
///
/// It takes the path a driver takes, with no debug launch arguments: pair by
/// typing the address, start a drive, watch the state the car computer sends,
/// open Details, end the drive. Every screen it records comes from the stream.
/// It only reads: it sends no pairing code and no settings request.
///
/// Run from mobile/ios with the bridge on port 8095. A skipped test fails this check.
///
///   run=$(mktemp -d) &&
///   TEST_RUNNER_PO_LIVE_BRIDGE=1 TEST_RUNNER_PO_BRIDGE_ADDRESS=127.0.0.1:8095 \
///     xcodebuild test -project PullOver.xcodeproj -scheme PullOver \
///     -destination 'platform=iOS Simulator,name=iPhone 18 Pro' \
///     -only-testing:PullOverUITests/LiveBridgeUITests/testPairStartADriveAndShowTheLiveState \
///     -resultBundlePath "$run/live.xcresult" &&
///   xcrun xcresulttool get test-results summary --path "$run/live.xcresult" > "$run/summary.json" &&
///   python3 -c 'import json, sys; sys.exit(json.load(sys.stdin)["passedTests"] != 1)' < "$run/summary.json" &&
///   xcrun xcresulttool export attachments --path "$run/live.xcresult" --output-path "$run/attachments"
@MainActor
final class LiveBridgeUITests: XCTestCase {
    private var app: XCUIApplication!
    private var address = ""

    /// The state words a live board can begin with. CONNECTING, LINK LOST and
    /// LINK ERROR are not in this list: they mean no state arrived.
    private static let stateWords = [
        "LISTENING", "SIREN", "CLEARING", "NOT SURE", "NO SOUND", "HELD", "RESTARTING", "STATE SERVICE DOWN",
    ]

    override func setUp() async throws {
        let env = ProcessInfo.processInfo.environment
        try XCTSkipUnless(env["PO_LIVE_BRIDGE"] == "1", "the live bridge run is opt-in")
        address = try XCTUnwrap(env["PO_BRIDGE_ADDRESS"], "set TEST_RUNNER_PO_BRIDGE_ADDRESS")
        continueAfterFailure = false
        app = XCUIApplication()
        app.launch()
    }

    private func button(_ title: String) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "label ==[c] %@", title)).firstMatch
    }

    private func element(labelContains text: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS[c] %@", text)).firstMatch
    }

    /// The warning board: one accessibility element whose label starts with a state word.
    private func board() -> XCUIElement {
        let predicates = Self.stateWords.map { NSPredicate(format: "label BEGINSWITH %@", "\($0).") }
        return app.descendants(matching: .any)
            .matching(NSCompoundPredicate(orPredicateWithSubpredicates: predicates)).firstMatch
    }

    private func shoot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func attach(_ name: String, _ lines: [String]) {
        let text = XCTAttachment(string: lines.joined(separator: "\n") + "\n")
        text.name = name
        text.lifetime = .keepAlways
        add(text)
    }

    private func utc() -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.string(from: Date())
    }

    func testPairStartADriveAndShowTheLiveState() {
        var record: [String] = ["address \(address)"]

        // Pair by typing the address. A bare address reads only.
        let pair = button("Pair with a car")
        if pair.waitForExistence(timeout: 10) {
            pair.tap()
            let field = app.textFields["Car address"]
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.tap()
            field.typeText(address)
            button("Check and pair").tap()
            XCTAssertTrue(element(labelContains: "Paired").waitForExistence(timeout: 15), "the bridge did not answer /health")
            record.append("\(utc()) pairing: Paired")
            button("Done").tap()
        } else {
            // An earlier pairing must be to this bridge, or the run would read another car.
            XCTAssertTrue(element(labelContains: address).waitForExistence(timeout: 5),
                          "the saved pairing is not \(address)")
            record.append("\(utc()) pairing: already paired to \(address) from an earlier run")
        }

        let start = button("Start drive")
        XCTAssertTrue(start.waitForExistence(timeout: 10))
        start.tap()
        record.append("\(utc()) tapped Start drive")
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let allow = springboard.alerts.buttons["Allow"]
        if allow.waitForExistence(timeout: 5) { allow.tap() }

        // A state from the car computer, not CONNECTING or a link screen.
        let live = board()
        XCTAssertTrue(live.waitForExistence(timeout: 20), "no state word arrived from the bridge")
        // Not the bundled demo drive. (A bridge may itself stream a REPLAY source, which the
        // app labels; that is still the bridge.)
        XCTAssertFalse(element(labelContains: "Recorded QNX run").exists, "the demo drive is playing, not the bridge")
        XCTAssertFalse(element(labelContains: "Prototype").exists)
        shoot("live-state-first")

        // What the board said, once a second for 30 s. Every sample must hold a state word:
        // a link screen (LINK LOST, LINK ERROR, CONNECTING) fails the run.
        var last = ""
        var missing = 0
        for _ in 0..<30 {
            let label = board().exists ? board().label : "(no state word on screen)"
            if !board().exists { missing += 1 }
            if label != last {
                record.append("\(utc()) board: \(label)")
                last = label
            }
            Thread.sleep(forTimeInterval: 1)
        }
        record.append("\(utc()) samples without a state word: \(missing) of 30")
        shoot("live-state-after-30s")

        // Details: the raw facts the car computer sent.
        let details = button("Details")
        XCTAssertTrue(details.waitForExistence(timeout: 5))
        details.tap()
        XCTAssertTrue(element(labelContains: "System").waitForExistence(timeout: 5))
        XCTAssertTrue(element(labelContains: address).exists, "Details does not show the bridge address")
        shoot("details")
        let texts = app.staticTexts.allElementsBoundByIndex.map(\.label).filter { !$0.isEmpty }
        record.append("\(utc()) details texts: \(texts.joined(separator: " | "))")
        button("Close").tap()

        let end = button("End drive")
        XCTAssertTrue(end.waitForExistence(timeout: 5))
        end.tap()
        record.append("\(utc()) tapped End drive")
        XCTAssertTrue(button("Start drive").waitForExistence(timeout: 5))
        attach("live-bridge-record.txt", record)
        XCTAssertEqual(missing, 0, "the link dropped during the 30 s window")
    }
}
