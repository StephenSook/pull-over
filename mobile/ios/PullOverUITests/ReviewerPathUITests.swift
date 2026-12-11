import XCTest

/// The path an App Review reviewer or a judge takes: a clean install, no car,
/// no account. Each test launches the app with no debug arguments, so it runs
/// exactly what a reviewer runs (the launch curtain and the notification
/// question included). Button labels are matched without case because the
/// poster buttons draw their titles in capitals.
@MainActor
final class ReviewerPathUITests: XCTestCase {
    private var app: XCUIApplication!

    override func setUp() async throws {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launch()
    }

    private func button(_ title: String) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "label ==[c] %@", title)).firstMatch
    }

    /// A button or a link, whichever SwiftUI made it.
    private func control(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label ==[c] %@", title)).firstMatch
    }

    private func element(labelContains text: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS[c] %@", text)).firstMatch
    }

    private func element(labelBeginsWith text: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@", text)).firstMatch
    }

    /// The first drive asks for notifications. A reviewer may answer either way.
    private func answerNotificationQuestionIfAsked() {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let allow = springboard.alerts.buttons["Allow"]
        if allow.waitForExistence(timeout: 5) { allow.tap() }
    }

    func testColdLaunchOffersTheDemoDriveAndSaysAdvisoryOnly() {
        XCTAssertTrue(button("Play demo drive").waitForExistence(timeout: 10))
        XCTAssertTrue(element(labelContains: "Advisory only. Do not handle your phone while you drive.").exists)
        // The app is complete; it never calls itself a prototype (guideline 2.2).
        XCTAssertFalse(element(labelContains: "Prototype").exists)
        XCTAssertTrue(element(labelContains: "REPLAY. Recorded QNX run. Not live data.").exists)
        XCTAssertTrue(element(labelContains: "QNX 8.0 in QEMU on a Mac").exists)
        XCTAssertFalse(element(labelContains: "PLACEHOLDER").exists)
    }

    func testDemoDrivePlaysTheRecordedRunThroughASirenToTheEnd() {
        let play = button("Play demo drive")
        XCTAssertTrue(play.waitForExistence(timeout: 10))
        play.tap()
        answerNotificationQuestionIfAsked()

        // The warning screen names the source while the demo runs.
        XCTAssertTrue(element(labelContains: "REPLAY. Recorded QNX run. Not live data.").waitForExistence(timeout: 5))
        XCTAssertTrue(element(labelContains: "Advisory only.").exists)
        XCTAssertFalse(element(labelContains: "Prototype").exists)
        // A replay says how fresh the sound was in words, never as a time.
        XCTAssertTrue(element(labelContains: "Sound fresh").exists || element(labelContains: "Sound late").exists)
        XCTAssertFalse(element(labelContains: "Sound age").exists)

        // The recorded siren arrives about 12.5 s in: the word, then the action.
        let siren = element(labelBeginsWith: "SIREN")
        XCTAssertTrue(siren.waitForExistence(timeout: 25))
        XCTAssertTrue(siren.label.contains("PULL OVER RIGHT"), siren.label)

        // The drive ends on its own, about 37 s in, and says it was a replay.
        XCTAssertTrue(element(labelContains: "Demo drive finished").waitForExistence(timeout: 45))
        XCTAssertTrue(element(labelContains: "That was a replay, not live data.").exists)
    }

    func testDemoDriveCanBeEndedAndShowsItsSourceInDetails() {
        let play = button("Play demo drive")
        XCTAssertTrue(play.waitForExistence(timeout: 10))
        play.tap()
        answerNotificationQuestionIfAsked()

        let details = button("Details")
        XCTAssertTrue(details.waitForExistence(timeout: 5))
        details.tap()
        XCTAssertTrue(element(labelContains: "Replay source").waitForExistence(timeout: 5))
        XCTAssertTrue(element(labelContains: "Dec 11, 2026, 04:07 UTC").exists)
        XCTAssertTrue(element(labelContains: "shown live only").exists)
        button("Close").tap()

        let end = button("End demo drive")
        XCTAssertTrue(end.waitForExistence(timeout: 5))
        end.tap()
        XCTAssertTrue(button("Play demo drive").waitForExistence(timeout: 5))
    }

    func testPairingRefusesAnAddressOutsideTheLocalNetwork() {
        let pair = button("Pair with a car")
        XCTAssertTrue(pair.waitForExistence(timeout: 10))
        pair.tap()

        let address = app.textFields["Car address"]
        XCTAssertTrue(address.waitForExistence(timeout: 5))
        address.tap()
        address.typeText("8.8.8.8:8090")
        button("Check and pair").tap()

        XCTAssertTrue(element(labelContains: "Pairing refused").waitForExistence(timeout: 5))
        XCTAssertTrue(element(labelContains: "Use a loopback, private, link-local or .local address.").exists)
        button("Cancel").tap()
        XCTAssertTrue(button("Play demo drive").waitForExistence(timeout: 5))
    }

    func testSettingsLinksThePrivacyPolicyAndSaysAdvisoryOnly() {
        let settings = app.tabBars.buttons["Settings"].exists ? app.tabBars.buttons["Settings"] : button("Settings")
        XCTAssertTrue(settings.waitForExistence(timeout: 10))
        settings.tap()

        let policy = control("Privacy policy")
        for _ in 0..<6 where !policy.isHittable { app.swipeUp() }
        XCTAssertTrue(policy.isHittable)
        XCTAssertTrue(element(labelContains: "Pull Over collects no data.").exists)
        XCTAssertTrue(control("Get help").exists)
        XCTAssertTrue(element(labelContains: "Advisory only. Do not handle your phone while you drive.").exists)
        XCTAssertFalse(element(labelContains: "Prototype").exists)
    }
}
