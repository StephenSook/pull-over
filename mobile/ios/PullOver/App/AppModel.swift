import Foundation
import Observation
import PullOverCore
import SwiftData

/// App-wide state: the paired car, the drive session and the drive log store.
@MainActor
@Observable
final class AppModel {
    private(set) var pairing: PairingInfo?
    /// A pairing link opened from outside the app, waiting for the driver to confirm it.
    var pendingPairingText: String?
    private(set) var logStoreProblem: String?

    let session = DriveSession()
    let container: ModelContainer

    @ObservationIgnored private let defaults = UserDefaults.standard
    private static let pairingKey = "pairing.v1"

    init() {
        if let data = defaults.data(forKey: Self.pairingKey),
           let saved = try? JSONDecoder().decode(PairingInfo.self, from: data) {
            // The address rule is checked again on every launch. A saved car
            // that fails it is forgotten, and the app starts as not paired.
            if let checked = PairingParser.recheck(saved) {
                pairing = checked
            } else {
                defaults.removeObject(forKey: Self.pairingKey)
            }
        }
        do {
            container = try ModelContainer(for: SirenEpisode.self, configurations: ModelConfiguration(isStoredInMemoryOnly: Self.logInMemory))
        } catch {
            // The log could not be opened on disk: keep it in memory and say so.
            logStoreProblem = "The drive log could not be opened, so it is not being saved."
            container = try! ModelContainer(for: SirenEpisode.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        }
        let context = container.mainContext
        session.onEpisodeClosed = { record in
            context.insert(SirenEpisode(record))
            try? context.save()
        }
        session.endLeftoverActivities()
    }

    /// Screenshot runs keep the log in memory so they never touch a saved log.
    private static var logInMemory: Bool {
        #if DEBUG
        return DebugLaunch.usesMemoryLog
        #else
        return false
        #endif
    }

    func savePairing(_ info: PairingInfo) {
        pairing = info
        if let data = try? JSONEncoder().encode(info) {
            defaults.set(data, forKey: Self.pairingKey)
        }
    }

    func forgetPairing() {
        if case .live = session.mode { session.stop() }
        pairing = nil
        defaults.removeObject(forKey: Self.pairingKey)
    }

    /// pullover://pair?url=...&code=... opens the pairing screen pre-filled.
    /// It never pairs on its own: the driver confirms. A link to an address
    /// that is not private still opens the screen, which says it is refused.
    func handle(url: URL) -> Bool {
        guard url.scheme?.lowercased() == "pullover" else { return false }
        switch PairingParser.check(url.absoluteString) {
        case .success, .failure(.notPrivate):
            pendingPairingText = url.absoluteString
            return true
        case .failure(.notAnAddress):
            return false
        }
    }

    func loadDemoReplay() -> DemoReplay? {
        guard let url = Bundle.main.url(forResource: DemoReplay.resourceName, withExtension: "jsonl"),
              let text = try? String(contentsOf: url, encoding: .utf8),
              let lines = try? ReplayFile.parse(text)
        else { return nil }
        return DemoReplay(lines: lines, isPlaceholder: DemoReplay.resourceName.hasPrefix("PLACEHOLDER"))
    }
}

struct DemoReplay {
    /// The bundled replay. Today a placeholder; replaced by a recording of a
    /// real QNX run before any store submission (see mobile/ios/README.md).
    static let resourceName = "PLACEHOLDER-ios-replay-not-a-real-run"

    let lines: [ReplayLine]
    let isPlaceholder: Bool
}
