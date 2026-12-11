import Foundation
import PullOverCore
import UserNotifications

/// A time-sensitive local notification when a siren starts while the app is
/// not on screen. iOS suspends a backgrounded app after a short grace period,
/// so this works only during that period; the car's dash is the real warning.
@MainActor
final class AlertNotifier {
    static let sirenID = "pullover.siren"

    private(set) var status: UNAuthorizationStatus = .notDetermined

    func requestAuthorizationIfNeeded() async {
        let center = UNUserNotificationCenter.current()
        let settings = await center.notificationSettings()
        if settings.authorizationStatus == .notDetermined {
            _ = try? await center.requestAuthorization(options: [.alert, .sound, .badge])
            status = await center.notificationSettings().authorizationStatus
        } else {
            status = settings.authorizationStatus
        }
    }

    func refreshStatus() async {
        status = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
    }

    func postSiren(side: PullOverSide, sourceLabel: String?) {
        let content = UNMutableNotificationContent()
        let copy = Self.sirenCopy(side: side, sourceLabel: sourceLabel)
        content.title = copy.title
        content.body = copy.body
        content.interruptionLevel = .timeSensitive
        content.sound = .default
        content.threadIdentifier = Self.sirenID
        let request = UNNotificationRequest(identifier: Self.sirenID, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request) { _ in }
    }

    /// The words of the siren notification: the state word, the source label
    /// when the data is not live, the action, and where to look.
    static func sirenCopy(side: PullOverSide, sourceLabel: String?) -> (title: String, body: String) {
        (
            title: sourceLabel.map { "SIREN (\($0))" } ?? "SIREN",
            body: "\(Presenter.sideInstruction(side)). \(Presenter.watchTheDash)."
        )
    }

    /// The siren is over on a live link: no stale alert stays on the lock screen.
    func clearSiren() {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: [Self.sirenID])
        center.removeDeliveredNotifications(withIdentifiers: [Self.sirenID])
    }
}
