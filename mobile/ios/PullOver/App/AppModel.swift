import Foundation
import Observation
import PullOverCore
import Security
import SwiftData

/// App-wide state: the paired car, the drive session and the drive log store.
@MainActor
@Observable
final class AppModel {
    private(set) var pairing: PairingInfo?
    /// A pairing link opened from outside the app, waiting for the driver to confirm it.
    var pendingPairingText: String?
    private(set) var logStoreProblem: String?
    private(set) var logSaveProblem: String?

    let session = DriveSession()
    let settings = PendingRequest<SettingsAnswer>()
    let container: ModelContainer

    @ObservationIgnored private let defaults = UserDefaults.standard
    private static let pairingKey = "pairing.v1"

    init() {
        do {
            container = try ModelContainer(for: SirenEpisode.self, configurations: ModelConfiguration(isStoredInMemoryOnly: Self.logInMemory))
        } catch {
            // The log could not be opened on disk: keep it in memory and say so.
            logStoreProblem = "The drive log could not be opened, so it is not being saved."
            container = try! ModelContainer(for: SirenEpisode.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        }
        if let data = defaults.data(forKey: Self.pairingKey),
           let saved = try? JSONDecoder().decode(PairingInfo.self, from: data) {
            // The address rule is checked again on every launch. A saved car
            // that fails it is forgotten, and the app starts as not paired.
            let addressOnly = PairingInfo(baseURL: saved.baseURL, code: nil)
            if var checked = PairingParser.recheck(addressOnly) {
                checked.code = readCode(for: checked)
                if let oldCode = saved.code, PairingParser.isValidCode(oldCode), checked.code == nil {
                    checked.code = oldCode
                    storeCode(for: checked)
                }
                pairing = checked
                if saved.code != nil { persistAddress(addressOnly) }
            } else {
                defaults.removeObject(forKey: Self.pairingKey)
            }
        }
        let context = container.mainContext
        session.onEpisodeClosed = { [weak self] record in
            guard let self else { return }
            context.insert(SirenEpisode(record))
            self.saveLog(context)
        }
        session.endLeftoverActivities()
    }

    func saveLog(_ context: ModelContext) {
        logSaveProblem = DriveLog.save(context.save, rollback: context.rollback)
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
        if case .live(let car) = session.mode, car.baseURL != info.baseURL {
            session.stop()
        }
        if pairing != info { settings.cancel() }
        if let previous = pairing, previous.baseURL != info.baseURL {
            SecItemDelete(codeQuery(for: previous) as CFDictionary)
        }
        storeCode(for: info)
        pairing = info
        persistAddress(PairingInfo(baseURL: info.baseURL, code: nil))
    }

    func forgetPairing() {
        settings.cancel()
        if case .live = session.mode { session.stop() }
        if let pairing { SecItemDelete(codeQuery(for: pairing) as CFDictionary) }
        pairing = nil
        defaults.removeObject(forKey: Self.pairingKey)
    }

    private func persistAddress(_ addressOnly: PairingInfo) {
        if let data = try? JSONEncoder().encode(addressOnly) {
            defaults.set(data, forKey: Self.pairingKey)
        }
    }

    private func codeQuery(for pairing: PairingInfo) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "com.stephensookra.pullover.pairing",
            kSecAttrAccount as String: pairing.baseURL.absoluteString,
        ]
    }

    private func readCode(for pairing: PairingInfo) -> String? {
        var query = codeQuery(for: pairing)
        query[kSecReturnData as String] = true
        var result: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data, let code = String(data: data, encoding: .utf8),
              PairingParser.isValidCode(code)
        else { return nil }
        return code
    }

    private func storeCode(for pairing: PairingInfo) {
        var query = codeQuery(for: pairing)
        guard let code = pairing.code else {
            SecItemDelete(query as CFDictionary)
            return
        }
        let data = Data(code.utf8)
        let update = [kSecValueData as String: data]
        if SecItemUpdate(query as CFDictionary, update as CFDictionary) == errSecItemNotFound {
            query[kSecValueData as String] = data
            query[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            SecItemAdd(query as CFDictionary, nil)
        }
    }

    /// pullover://pair?url=...&code=... opens the pairing screen pre-filled.
    /// It never pairs on its own: the driver confirms. A link to an address
    /// that is not private still opens the screen, which says it is refused.
    func handle(url: URL) -> Bool {
        guard url.scheme?.lowercased() == "pullover" else { return false }
        pendingPairingText = url.absoluteString
        return true
    }

    func loadDemoReplay() -> DemoReplay? {
        guard let url = Bundle.main.url(forResource: DemoReplay.resourceName, withExtension: "jsonl"),
              let text = try? String(contentsOf: url, encoding: .utf8),
              let lines = try? ReplayFile.parse(text)
        else { return nil }
        return DemoReplay(lines: lines, isPlaceholder: DemoReplay.resourceName.uppercased().contains("PLACEHOLDER"))
    }
}

struct DemoReplay {
    /// The bundled replay: the recorded dash stream of a real QNX run
    /// (`DemoDrive` in PullOverCore names its source and pins its hash).
    static let resourceName = DemoDrive.resourceName

    let lines: [ReplayLine]
    let isPlaceholder: Bool
}
