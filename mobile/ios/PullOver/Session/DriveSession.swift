import Foundation
import Observation
import PullOverCore
import SwiftUI
import UIKit

/// One drive: a live link to the car computer or a demo replay. Both feed the
/// same LinkMonitor, so the screens, haptics, Live Activity and drive log
/// behave the same way. The phone is never on the safety path.
@MainActor
@Observable
final class DriveSession {
    enum Mode: Equatable {
        case idle
        case live(PairingInfo)
        case demo(isPlaceholder: Bool)
    }

    private(set) var mode: Mode = .idle
    private(set) var display: LinkDisplay = .idle
    /// Monotonic milliseconds, refreshed every tick so ages on screen move.
    private(set) var nowMs = 0
    /// The last accepted state object (side, source and details).
    private(set) var latestObject: CarState?
    private(set) var demoFinished = false

    var onEpisodeClosed: ((SirenEpisodeRecord) -> Void)?

    @ObservationIgnored let haptics = HapticAlarm()
    @ObservationIgnored let notifier = AlertNotifier()
    @ObservationIgnored let activity = LiveActivityController()

    @ObservationIgnored private var monitor = LinkMonitor()
    @ObservationIgnored private var tracker = EpisodeTracker()
    @ObservationIgnored private var feedTask: Task<Void, Never>?
    @ObservationIgnored private var tickTask: Task<Void, Never>?
    @ObservationIgnored private let clock = ContinuousClock()
    @ObservationIgnored private let origin: ContinuousClock.Instant
    @ObservationIgnored private var backgroundTask: UIBackgroundTaskIdentifier = .invalid

    static let tickMs = 100

    init() {
        origin = clock.now
    }

    var isActive: Bool { mode != .idle }

    var isDemo: Bool {
        if case .demo = mode { return true }
        return false
    }

    /// What the data is when it is not live. A demo drive is always a replay.
    private var shownSource: StateSource? {
        guard isActive else { return nil }
        let source = latestObject?.source
        if isDemo, source != .mixed { return .replay }
        return source
    }

    var isPlaceholder: Bool {
        if case .demo(let isPlaceholder) = mode { return isPlaceholder }
        return false
    }

    /// The short source word for small places: "REPLAY", "MIXED" or nil.
    var sourceLabel: String? {
        if screen.recall != nil && screen.tone == .link, shownSource == .live { return "LIVE" }
        return Presenter.sourceLabel(shownSource)
    }

    /// The source chips. Shown on every screen while there are any.
    var sourceChips: [String] {
        guard isActive else { return [] }
        return Presenter.sourceChips(
            source: shownSource, placeholder: isPlaceholder,
            recalled: screen.recall != nil && screen.tone == .link, recordedRun: isDemo
        )
    }

    /// A demo drive is a replay: its screens say how fresh the sound was in
    /// words and show no time readings from the recording.
    var screen: ScreenText { Presenter.screen(for: display, nowMs: nowMs, lastAccepted: monitor.current, replay: isDemo) }

    // MARK: - Starting and stopping

    func startLive(_ pairing: PairingInfo) {
        stop()
        mode = .live(pairing)
        begin(driveName: "Drive")
        let client = StateStreamClient(stateURL: pairing.stateURL)
        let sink: @Sendable (LinkInput) async -> Bool = { [weak self] input in
            await self?.receive(input) ?? false
        }
        // The stream is read off the main actor; each input hops back to it.
        feedTask = Task.detached {
            await client.run(sink)
        }
    }

    func startDemo(_ replay: DemoReplay) {
        stop()
        mode = .demo(isPlaceholder: replay.isPlaceholder)
        begin(driveName: "Demo drive")
        let timeline = ReplayFile.timeline(replay.lines)
        feedTask = Task { [weak self] in
            let clock = ContinuousClock()
            let start = clock.now
            self?.receive(.connectionOpened)
            for entry in timeline {
                do {
                    try await Task.sleep(until: start.advanced(by: .milliseconds(entry.tMs)), clock: clock)
                } catch {
                    return
                }
                self?.receive(.item(entry.item))
            }
            // Hold the last state briefly, then end the drive cleanly instead
            // of letting the silence read as LINK LOST.
            try? await Task.sleep(for: .seconds(1))
            guard !Task.isCancelled else { return }
            self?.stop()
            self?.demoFinished = true
        }
    }

    func stop() {
        feedTask?.cancel()
        feedTask = nil
        tickTask?.cancel()
        tickTask = nil
        let now = elapsedMs()
        if let record = tracker.finish(atMs: now) {
            onEpisodeClosed?(record)
        }
        tracker = EpisodeTracker()
        monitor.stop()
        haptics.stopSiren()
        notifier.clearSiren()
        let wasActive = isActive
        mode = .idle
        latestObject = nil
        display = .idle
        nowMs = now
        if wasActive {
            activity.end()
            UIApplication.shared.isIdleTimerDisabled = false
        }
        endBackgroundTask()
    }

    func endLeftoverActivities() {
        activity.endAll()
    }

    // MARK: - App lifecycle

    func scenePhaseChanged(_ phase: ScenePhase) {
        switch phase {
        case .background:
            guard isActive, backgroundTask == .invalid else { return }
            // iOS gives a short grace period before suspending the app. While it
            // lasts, the stream stays open and a siren still posts a notification.
            backgroundTask = UIApplication.shared.beginBackgroundTask(withName: "drive") { [weak self] in
                MainActor.assumeIsolated { self?.endBackgroundTask() }
            }
        case .active:
            endBackgroundTask()
            if display.isLiveSiren { haptics.resumeIfNeeded() }
            refresh()
        default:
            break
        }
    }

    // MARK: - Private

    private func begin(driveName: String) {
        monitor.start(atMs: elapsedMs())
        tracker = EpisodeTracker(isPlaceholder: isPlaceholder)
        latestObject = nil
        demoFinished = false
        refresh()
        activity.start(driveName: driveName, content: contentState())
        // The warning screen stays awake for the whole drive.
        UIApplication.shared.isIdleTimerDisabled = true
        startTicking()
        #if DEBUG
        // Screenshot runs must not stop on the permission question.
        if DebugLaunch.isScripted { return }
        #endif
        Task { await notifier.requestAuthorizationIfNeeded() }
    }

    private func startTicking() {
        tickTask?.cancel()
        tickTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(Self.tickMs))
                self?.refresh()
            }
        }
    }

    @discardableResult
    private func receive(_ input: LinkInput) -> Bool {
        guard isActive, !Task.isCancelled else { return false }
        monitor.handle(input, atMs: elapsedMs())
        refresh()
        return !monitor.streamFailed
    }

    private func refresh() {
        guard isActive else { return }
        let now = elapsedMs()
        nowMs = now
        latestObject = monitor.current?.object ?? latestObject
        let next = monitor.display(atMs: now)
        if next != display {
            let previous = display
            display = next
            if let record = tracker.observe(next, atMs: now, wallClock: Date()) {
                onEpisodeClosed?(record)
            }
            react(from: previous, to: next)
        }
        activity.update(contentState())
    }

    private func react(from previous: LinkDisplay, to next: LinkDisplay) {
        let wasSiren = previous.isLiveSiren
        let isSiren = next.isLiveSiren
        if isSiren, !wasSiren, let object = next.liveObject {
            haptics.startSiren()
            if UIApplication.shared.applicationState != .active {
                notifier.postSiren(side: object.side, sourceLabel: sourceLabel)
            }
            AccessibilityNotification.Announcement(Presenter.liveScreen(
                LiveInfo(object: object, receivedAtMs: 0), nowMs: nowMs, replay: isDemo
            ).accessibilityLabel).post()
        } else if wasSiren, !isSiren {
            haptics.stopSiren()
            if case .live = next {
                notifier.clearSiren()
            }
        }
        // VoiceOver hears every change of meaning, not only the siren.
        let before = Presenter.screen(for: previous, nowMs: nowMs, replay: isDemo).key
        let after = Presenter.screen(for: next, nowMs: nowMs, replay: isDemo)
        if !(isSiren && !wasSiren), before != after.key {
            AccessibilityNotification.Announcement(after.accessibilityLabel).post()
        }
        // The phone lost the car: a distinct, gentler pattern so a driver who
        // cannot hear still knows this phone stopped being a second sense.
        var wasLive = false
        if case .live = previous { wasLive = true }
        switch next {
        case .lost, .error:
            if wasLive { haptics.playLinkLost() }
        default:
            break
        }
    }

    private func contentState() -> PullOverActivityAttributes.ContentState {
        Self.activityContent(text: screen, display: display, sourceLabel: sourceLabel, isPlaceholder: isPlaceholder, replay: isDemo)
    }

    /// What the Live Activity shows for a screen.
    static func activityContent(
        text: ScreenText, display: LinkDisplay, sourceLabel: String?, isPlaceholder: Bool, replay: Bool = false
    ) -> PullOverActivityAttributes.ContentState {
        var age: String?
        if case .live(let info) = display {
            age = Presenter.activityAge(info.object, replay: replay)
        }
        return PullOverActivityAttributes.ContentState(
            word: text.word, action: text.action, line: text.recall.map { "\(text.line) \($0)" } ?? text.line,
            shape: text.shape.rawValue, tone: text.tone.rawValue, sourceLabel: sourceLabel,
            isPlaceholder: isPlaceholder, ageText: age, reminder: text.reminder
        )
    }

    private func endBackgroundTask() {
        guard backgroundTask != .invalid else { return }
        UIApplication.shared.endBackgroundTask(backgroundTask)
        backgroundTask = .invalid
    }

    private func elapsedMs() -> Int {
        let elapsed = clock.now - origin
        let parts = elapsed.components
        return Int(parts.seconds) * 1_000 + Int(parts.attoseconds / 1_000_000_000_000_000)
    }
}
