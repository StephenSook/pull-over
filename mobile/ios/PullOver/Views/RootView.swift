import PullOverCore
import SwiftUI

enum RootTab: Hashable {
    case live, log, settings
}

struct RootView: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Environment(\.scenePhase) private var scenePhase
    @State private var tab: RootTab = .live
    @State private var pairingRequest: PairingRequest?

    var body: some View {
        ZStack {
            TabView(selection: $tab) {
                Tab("Live", systemImage: "car", value: RootTab.live) {
                    LiveView(onPair: { pairingRequest = PairingRequest(prefill: nil) })
                }
                Tab("Log", systemImage: "list.bullet.rectangle", value: RootTab.log) {
                    DriveLogView()
                }
                Tab("Settings", systemImage: "gearshape", value: RootTab.settings) {
                    SettingsView(onPair: { pairingRequest = PairingRequest(prefill: nil) })
                }
            }

            if session.display.isLiveSiren, let object = session.display.liveObject {
                SirenAlertView(object: object, sourceLabel: session.sourceLabel, sourceNote: session.sourceNote)
                    .transition(.opacity)
                    .zIndex(1)
            }
        }
        .animation(.easeInOut(duration: 0.2), value: session.display.isLiveSiren)
        .sheet(item: $pairingRequest) { request in
            PairingView(prefill: request.prefill)
        }
        .onOpenURL { url in
            if model.handle(url: url) {
                pairingRequest = PairingRequest(prefill: model.pendingPairingText)
                model.pendingPairingText = nil
            }
        }
        .onChange(of: scenePhase) { _, phase in
            session.scenePhaseChanged(phase)
        }
        .onChange(of: session.display.isLiveSiren) { _, isSiren in
            // Nothing covers the siren alert.
            if isSiren { pairingRequest = nil }
        }
    }
}

struct PairingRequest: Identifiable {
    let id = UUID()
    let prefill: String?
}
