import XCTest

/// App Store screenshots of the real demo drive, taken when each state is on
/// screen rather than at a guessed time. Opt-in: it runs only with
/// TEST_RUNNER_PO_SCREENSHOTS=1, so the normal test run skips it (and says so).
/// Debug launch arguments only start the demo drive or open a tab; every
/// state on screen comes from the bundled recording.
///
///   xcodebuild test ... -only-testing:PullOverUITests/AppStoreScreenshots
///   xcrun xcresulttool export attachments --path <result>.xcresult --output-path <dir>
@MainActor
final class AppStoreScreenshots: XCTestCase {
    private var app: XCUIApplication!

    override func setUp() async throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["PO_SCREENSHOTS"] == "1", "screenshots are opt-in")
        continueAfterFailure = false
        app = XCUIApplication()
    }

    private func launch(_ arguments: [String]) {
        app.terminate()
        app.launchArguments = arguments
        app.launch()
    }

    private func any(_ format: String, _ text: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: format, text)).firstMatch
    }

    private func shoot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    func testHomeAndSettings() {
        launch(["-po-memory-log"])
        XCTAssertTrue(any("label ==[c] %@", "Play demo drive").waitForExistence(timeout: 10))
        shoot("01-home")

        launch(["-po-memory-log", "-po-tab", "settings"])
        XCTAssertTrue(any("label CONTAINS[c] %@", "Pull over side").waitForExistence(timeout: 10))
        shoot("06-settings")
    }

    func testDemoDriveStatesAndLog() {
        launch(["-po-memory-log", "-po-drive", "demo"])
        XCTAssertTrue(any("label BEGINSWITH %@", "LISTENING").waitForExistence(timeout: 15))
        shoot("02-demo-listening")

        XCTAssertTrue(any("label BEGINSWITH %@", "SIREN").waitForExistence(timeout: 20))
        shoot("03-siren")

        // The same clip after the stereo process was killed: the car computer
        // reports the stereo reference lost and still raises SIREN.
        let second = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label BEGINSWITH %@ AND label CONTAINS %@", "SIREN", "raw mic")).firstMatch
        XCTAssertTrue(second.waitForExistence(timeout: 30))
        shoot("04-siren-stereo-gone")

        XCTAssertTrue(any("label CONTAINS[c] %@", "Demo drive finished").waitForExistence(timeout: 20))
        app.tabBars.buttons["Log"].tap()
        XCTAssertTrue(any("label BEGINSWITH %@", "Siren").waitForExistence(timeout: 5))
        shoot("07-drive-log")
    }

    func testDetailsNamesTheReplaySource() {
        launch(["-po-memory-log", "-po-drive", "demo", "-po-details"])
        XCTAssertTrue(any("label CONTAINS[c] %@", "Replay source").waitForExistence(timeout: 10))
        shoot("05-details")
    }
}
