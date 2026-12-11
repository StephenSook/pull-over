import ActivityKit
import Foundation

/// Lock screen and Dynamic Island while a drive is active. Each update carries
/// a stale date a few seconds ahead: if the app stops updating (for example
/// iOS suspended it), the activity shows "Not updating" instead of an old state.
@MainActor
final class LiveActivityController {
    typealias Content = PullOverActivityAttributes.ContentState

    static let staleAfterSeconds: TimeInterval = 4
    static let routineUpdateSeconds: TimeInterval = 1.5

    /// The activity is kept by id: Activity is not Sendable, so each update
    /// looks it up inside a nonisolated helper.
    private var activityID: String?
    /// Updates run one after another so they reach the lock screen in order.
    private var lastUpdate: Task<Void, Never>?
    private var lastSent: Content?
    private var lastSentAt = Date.distantPast
    private(set) var lastProblem: String?

    var areEnabled: Bool { ActivityAuthorizationInfo().areActivitiesEnabled }

    func start(driveName: String, content: Content) {
        end()
        guard areEnabled else {
            lastProblem = "Live Activities are off for Pull Over in iOS Settings."
            return
        }
        do {
            let activity = try Activity.request(
                attributes: PullOverActivityAttributes(driveName: driveName),
                content: ActivityContent(state: content, staleDate: Date().addingTimeInterval(Self.staleAfterSeconds)),
                pushType: nil
            )
            activityID = activity.id
            lastSent = content
            lastSentAt = Date()
            lastProblem = nil
        } catch {
            lastProblem = "Live Activity did not start: \(error.localizedDescription)"
        }
    }

    /// State changes go out at once; ages and other small changes at most
    /// every 1.5 s, which also keeps the stale date moving.
    func update(_ content: Content) {
        guard let activityID else { return }
        let changed = lastSent.map {
            $0.word != content.word || $0.tone != content.tone || $0.action != content.action
                || $0.sourceLabel != content.sourceLabel || $0.shape != content.shape
        } ?? true
        // Routine sends go out even when nothing changed, to move the stale date.
        let due = Date().timeIntervalSince(lastSentAt) >= Self.routineUpdateSeconds
        guard changed || due else { return }
        lastSent = content
        lastSentAt = Date()
        let payload = ActivityContent(state: content, staleDate: Date().addingTimeInterval(Self.staleAfterSeconds))
        enqueue { await Self.send(payload, toActivity: activityID) }
    }

    func end() {
        guard let activityID else { return }
        self.activityID = nil
        lastSent = nil
        enqueue { await Self.end(activityID: activityID) }
    }

    /// Activities left over from an earlier run of the app.
    func endAll() {
        enqueue { await Self.endAllActivities() }
    }

    private func enqueue(_ work: @escaping @Sendable () async -> Void) {
        let previous = lastUpdate
        lastUpdate = Task {
            await previous?.value
            await work()
        }
    }

    private nonisolated static func send(_ payload: ActivityContent<Content>, toActivity id: String) async {
        guard let activity = Activity<PullOverActivityAttributes>.activities.first(where: { $0.id == id }) else { return }
        await activity.update(payload)
    }

    private nonisolated static func end(activityID id: String) async {
        guard let activity = Activity<PullOverActivityAttributes>.activities.first(where: { $0.id == id }) else { return }
        await activity.end(nil, dismissalPolicy: .immediate)
    }

    private nonisolated static func endAllActivities() async {
        for leftover in Activity<PullOverActivityAttributes>.activities {
            await leftover.end(nil, dismissalPolicy: .immediate)
        }
    }
}
