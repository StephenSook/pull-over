import CoreHaptics
import Foundation

/// The strong siren pattern repeats for as long as SIREN lasts. It plays only
/// on phones with a Taptic Engine and only while the app is on screen (iOS
/// stops haptics in the background); the notification covers the background.
@MainActor
final class HapticAlarm {
    let isSupported = CHHapticEngine.capabilitiesForHardware().supportsHaptics
    private(set) var lastProblem: String?

    private var engine: CHHapticEngine?
    private var sirenPlayer: CHHapticAdvancedPatternPlayer?
    private var sirenWanted = false
    private var previewTask: Task<Void, Never>?

    /// One cycle every 1.2 s: three hard taps, then a long buzz.
    static let sirenLoopSeconds = 1.2

    func startSiren() {
        previewTask?.cancel()
        sirenWanted = true
        playSiren()
    }

    func stopSiren() {
        sirenWanted = false
        stopPlayer()
    }

    /// Restart after the app returns to the screen.
    func resumeIfNeeded() {
        if sirenWanted, sirenPlayer == nil { playSiren() }
    }

    /// Two soft taps: this phone lost the link to the car computer.
    func playLinkLost() {
        guard isSupported else { return }
        do {
            let engine = try runningEngine()
            let player = try engine.makePlayer(with: Self.linkLostPattern())
            try player.start(atTime: CHHapticTimeImmediate)
        } catch {
            lastProblem = "Haptics failed: \(error.localizedDescription)"
        }
    }

    /// Lets the driver feel the siren pattern for a few seconds from Settings.
    func preview(seconds: Double = 3.6) {
        guard isSupported, !sirenWanted else { return }
        playSiren()
        previewTask?.cancel()
        previewTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(seconds))
            guard !Task.isCancelled, let self, !self.sirenWanted else { return }
            self.stopPlayer()
        }
    }

    // MARK: - Private

    private func playSiren() {
        guard isSupported else { return }
        stopPlayer()
        do {
            let engine = try runningEngine()
            let player = try engine.makeAdvancedPlayer(with: Self.sirenPattern())
            player.loopEnabled = true
            player.loopEnd = Self.sirenLoopSeconds
            try player.start(atTime: CHHapticTimeImmediate)
            sirenPlayer = player
            lastProblem = nil
        } catch {
            lastProblem = "Haptics failed: \(error.localizedDescription)"
        }
    }

    private func stopPlayer() {
        try? sirenPlayer?.stop(atTime: CHHapticTimeImmediate)
        sirenPlayer = nil
    }

    private func runningEngine() throws -> CHHapticEngine {
        if let engine {
            try engine.start()
            return engine
        }
        let engine = try CHHapticEngine()
        engine.playsHapticsOnly = true
        engine.isAutoShutdownEnabled = false
        engine.stoppedHandler = { [weak self] _ in
            Task { @MainActor in self?.engineStopped() }
        }
        engine.resetHandler = { [weak self] in
            Task { @MainActor in self?.engineReset() }
        }
        try engine.start()
        self.engine = engine
        return engine
    }

    private func engineStopped() {
        // The system stopped the engine (for example the app left the screen).
        sirenPlayer = nil
    }

    private func engineReset() {
        sirenPlayer = nil
        if sirenWanted { playSiren() }
    }

    static func sirenPattern() throws -> CHHapticPattern {
        var events: [CHHapticEvent] = []
        for time in [0.0, 0.15, 0.30] {
            events.append(CHHapticEvent(
                eventType: .hapticTransient,
                parameters: [
                    CHHapticEventParameter(parameterID: .hapticIntensity, value: 1.0),
                    CHHapticEventParameter(parameterID: .hapticSharpness, value: 1.0),
                ],
                relativeTime: time
            ))
        }
        events.append(CHHapticEvent(
            eventType: .hapticContinuous,
            parameters: [
                CHHapticEventParameter(parameterID: .hapticIntensity, value: 1.0),
                CHHapticEventParameter(parameterID: .hapticSharpness, value: 0.4),
            ],
            relativeTime: 0.45,
            duration: 0.5
        ))
        return try CHHapticPattern(events: events, parameters: [])
    }

    static func linkLostPattern() throws -> CHHapticPattern {
        let events = [0.0, 0.3].map { time in
            CHHapticEvent(
                eventType: .hapticTransient,
                parameters: [
                    CHHapticEventParameter(parameterID: .hapticIntensity, value: 0.6),
                    CHHapticEventParameter(parameterID: .hapticSharpness, value: 0.2),
                ],
                relativeTime: time
            )
        }
        return try CHHapticPattern(events: events, parameters: [])
    }
}
