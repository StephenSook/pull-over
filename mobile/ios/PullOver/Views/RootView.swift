import PullOverCore
import SwiftUI

enum RootTab: Hashable {
    case live, log, settings
}

struct RootView: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var tab: RootTab = RootView.firstTab
    @State private var pairingRequest: PairingRequest?
    @State private var curtainDone = RootView.skipCurtain

    var body: some View {
        ZStack {
            TabView(selection: $tab) {
                Tab("Live", systemImage: "car.fill", value: RootTab.live) {
                    LiveView(onPair: { pairingRequest = PairingRequest(prefill: nil) })
                }
                Tab("Log", systemImage: "list.bullet.rectangle.fill", value: RootTab.log) {
                    DriveLogView()
                }
                Tab("Settings", systemImage: "gearshape.fill", value: RootTab.settings) {
                    SettingsView(onPair: { pairingRequest = PairingRequest(prefill: nil) })
                }
            }
            .tint(BrandTheme(scheme).focus)

            if session.display.isLiveSiren {
                // A cut, never a fade: nothing moves when the alert arrives.
                SirenAlertView(screen: session.screen, chips: session.sourceChips)
                    .zIndex(1)
            }

            if !curtainDone, !reduceMotion, !session.isActive {
                LaunchCurtain(topIsSignal: scheme != .dark) { curtainDone = true }
                    .zIndex(2)
            }
        }
        .sheet(item: $pairingRequest) { request in
            PairingView(prefill: request.prefill)
        }
        .onOpenURL { url in
            // A link only fills in the pairing screen. The driver confirms it.
            if model.handle(url: url) { presentPendingPairing() }
        }
        .onChange(of: scenePhase) { _, phase in
            session.scenePhaseChanged(phase)
        }
        .onChange(of: session.display.isLiveSiren) { _, isSiren in
            // Nothing covers the siren alert.
            if !isSiren {
                presentPendingPairing()
                return
            }
            guard pairingRequest != nil else { return }
            var cut = Transaction()
            cut.disablesAnimations = true
            withTransaction(cut) { pairingRequest = nil }
        }
        .task {
            #if DEBUG
            DebugLaunch.apply(model: model, session: session) { pairingRequest = PairingRequest(prefill: $0) }
            #endif
        }
    }

    private func presentPendingPairing() {
        guard !session.display.isLiveSiren, let text = model.pendingPairingText else { return }
        pairingRequest = PairingRequest(prefill: text)
        model.pendingPairingText = nil
    }

    private static var firstTab: RootTab {
        #if DEBUG
        return DebugLaunch.tab ?? .live
        #else
        return .live
        #endif
    }

    private static var skipCurtain: Bool {
        #if DEBUG
        return DebugLaunch.isScripted
        #else
        return false
        #endif
    }
}

struct PairingRequest: Identifiable {
    let id = UUID()
    let prefill: String?
}

/// The launch screen's exit: seven flat layers with bowl edges lift away, one
/// after the other. It runs once, never takes a tap, never covers a drive,
/// and is skipped with Reduce Motion on.
private struct LaunchCurtain: View {
    let topIsSignal: Bool
    let onDone: () -> Void
    @State private var lifted = false

    var body: some View {
        // Top layer first. It matches the launch screen ground.
        let stack = [Brand.signal, Brand.red, Brand.amber, Brand.paper, Brand.sky, Brand.blue, Brand.inkDeep]
        let layers = topIsSignal ? stack : stack.reversed()
        GeometryReader { proxy in
            let travel = proxy.size.height + Radius.bowl + 120
            ZStack {
                ForEach(Array(layers.enumerated()), id: \.offset) { index, color in
                    BowlEdge()
                        .fill(color)
                        .overlay {
                            if index == 0 {
                                BrandMark(
                                    ground: topIsSignal ? Brand.ink : Brand.signal,
                                    arrow: topIsSignal ? Brand.signal : Brand.ink
                                )
                                .frame(width: 96, height: 96)
                            }
                        }
                        .frame(height: proxy.size.height + Radius.bowl)
                        .offset(y: lifted ? -travel : 0)
                        .animation(
                            Motion.easeInOut(Motion.curtainLayerSeconds).delay(Double(index) * Motion.curtainStagger),
                            value: lifted
                        )
                        .zIndex(Double(layers.count - index))
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
        .task {
            lifted = true
            let total = Motion.curtainLayerSeconds + Double(layers.count - 1) * Motion.curtainStagger
            try? await Task.sleep(for: .seconds(total + 0.05))
            onDone()
        }
    }
}
