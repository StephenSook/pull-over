#if DEBUG
import PullOverCore
import SwiftData
import SwiftUI

/// Launch arguments for screenshots and manual checks. Debug builds only;
/// none of this is compiled into a release build.
///
///   -po-pair ADDRESS        save a pairing        -po-unpair          forget it
///   -po-drive live|demo     start a drive         -po-tab log|settings
///   -po-sheet-pairing       open pairing          -po-prefill TEXT    as from a link
///   -po-check               run "Check and pair"  -po-details         open Details
///   -po-memory-log          keep the log in memory (empty)
///   -po-seed-log            the same, with sample rows marked REPLAY
///   -po-send-side left      send a side request   -po-send-after-ms N
///   -po-gallery lock|lock2|island  draw the Live Activity views in the app
///   -po-landscape           turn the app to landscape
@MainActor
enum DebugLaunch {
    static let arguments = ProcessInfo.processInfo.arguments

    static func has(_ name: String) -> Bool { arguments.contains(name) }

    static func value(_ name: String) -> String? {
        guard let index = arguments.firstIndex(of: name), index + 1 < arguments.count else { return nil }
        return arguments[index + 1]
    }

    static var isScripted: Bool { arguments.contains { $0.hasPrefix("-po-") } }
    static var usesMemoryLog: Bool { has("-po-memory-log") || has("-po-seed-log") }
    static var gallery: String? { value("-po-gallery") }

    static var tab: RootTab? {
        switch value("-po-tab") {
        case "log": .log
        case "settings": .settings
        case "live": .live
        default: nil
        }
    }

    static func apply(model: AppModel, session: DriveSession, openPairing: (String?) -> Void) {
        guard isScripted else { return }
        let missing = Typeface.missing()
        print("po-debug fonts missing: \(missing.isEmpty ? "none" : missing.joined(separator: ", "))")
        if has("-po-unpair") { model.forgetPairing() }
        if let address = value("-po-pair"), let info = PairingParser.parse(address) {
            model.savePairing(info)
        }
        if has("-po-seed-log") { seedLog(model.container.mainContext) }
        switch value("-po-drive") {
        case "live":
            if let pairing = model.pairing { session.startLive(pairing) }
        case "demo":
            if let replay = model.loadDemoReplay() { session.startDemo(replay) }
        default:
            break
        }
        if has("-po-sheet-pairing") { openPairing(value("-po-prefill")) }
        if has("-po-landscape") {
            let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
            scenes.first?.requestGeometryUpdate(.iOS(interfaceOrientations: .landscapeRight))
        }
    }

    /// Sample rows for screenshots. All are marked REPLAY: none is a real siren.
    private static func seedLog(_ context: ModelContext) {
        let now = Date()
        let rows: [(Double, Int, SirenPattern, StateSource, Bool, String)] = [
            (-90, 7_300, .yelp, .replay, true, "state:CLEARING"),
            (-900, 12_400, .wail, .replay, false, "link_lost"),
            (-4_000, 4_100, .hilo, .mixed, true, "drive_ended"),
        ]
        for row in rows {
            context.insert(SirenEpisode(
                startedAt: now.addingTimeInterval(row.0), durationMs: row.1, pattern: row.2.rawValue,
                source: row.3.rawValue, linkStayedLive: row.4, endReason: row.5
            ))
        }
        try? context.save()
    }
}

/// The Live Activity views, drawn inside the app for screenshots. The lock
/// screen and the Dynamic Island draw these same views from the extension.
struct ActivityGallery: View {
    let page: String

    private struct Sample: Identifiable {
        let id: String
        let state: PullOverActivityAttributes.ContentState
        var isStale = false
        var driveName = "Drive"
    }

    private static func content(
        _ object: CarState, sourceLabel: String? = nil, placeholder: Bool = false
    ) -> PullOverActivityAttributes.ContentState {
        let display = LinkDisplay.live(LiveInfo(object: object, receivedAtMs: 0))
        return DriveSession.activityContent(
            text: Presenter.screen(for: display, nowMs: 0, replay: sourceLabel != nil), display: display,
            sourceLabel: sourceLabel, isPlaceholder: placeholder, replay: sourceLabel != nil
        )
    }

    private var samples: [Sample] {
        let lost = LinkDisplay.lost(LostInfo(
            lastHeardMs: 0, lastObject: CarState(seq: 4, bootID: "b", state: .siren), reconnecting: false
        ))
        let lostState = DriveSession.activityContent(
            text: Presenter.screen(for: lost, nowMs: 2_000), display: lost, sourceLabel: nil, isPlaceholder: false
        )
        let siren = CarState(seq: 2, bootID: "b", state: .siren, pattern: .yelp, trend: .closer)
        let all = [
            Sample(id: "listening", state: Self.content(CarState(seq: 1, bootID: "b", state: .listening))),
            Sample(id: "siren", state: Self.content(siren)),
            Sample(
                id: "siren-replay", state: Self.content(siren, sourceLabel: "REPLAY", placeholder: true),
                driveName: "Demo drive"
            ),
            Sample(id: "clearing", state: Self.content(CarState(seq: 3, bootID: "b", state: .clearing))),
            Sample(id: "not-sure", state: Self.content(CarState(seq: 3, bootID: "b", state: .inconclusive))),
            Sample(id: "no-sound", state: Self.content(CarState(seq: 3, bootID: "b", state: .noSound))),
            Sample(id: "link-lost", state: lostState),
            Sample(id: "stale", state: Self.content(siren), isStale: true),
        ]
        switch page {
        case "lock": return Array(all.prefix(4))
        case "lock2": return Array(all.suffix(4))
        default: return [all[0], all[1], all[2], all[6], all[7]]
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                Text("In-app drawing of the Live Activity views (\(page))")
                    .font(.poSmall)
                ForEach(samples) { sample in
                    let shown = ActivityShown(state: sample.state, isStale: sample.isStale)
                    if page.hasPrefix("lock") {
                        ActivityLockScreenView(shown: shown, driveName: sample.driveName)
                            .clipShape(RoundedRectangle(cornerRadius: 24))
                            .containerShape(RoundedRectangle(cornerRadius: 24))
                    } else {
                        island(shown)
                    }
                }
            }
            .padding(12)
        }
        .background(Color.gray.opacity(0.35))
    }

    private func island(_ shown: ActivityShown) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 12) {
                // Compact.
                HStack {
                    ActivityIslandShape(shown: shown, size: 22)
                    Spacer(minLength: 70)
                    ActivityIslandCompactWord(shown: shown)
                }
                .padding(.horizontal, 10)
                .frame(height: 37)
                .background(.black, in: Capsule())
                .fixedSize()
                // Minimal.
                ActivityIslandShape(shown: shown, size: 20)
                    .frame(width: 37, height: 37)
                    .background(.black, in: Circle())
            }
            // Expanded.
            VStack(spacing: 6) {
                HStack {
                    ActivityIslandShape(shown: shown, size: 44)
                    Spacer()
                    ActivityIslandCenter(shown: shown)
                    Spacer()
                    ActivityIslandTrailing(shown: shown).frame(minWidth: 44)
                }
                ActivityIslandBottom(shown: shown)
            }
            .padding(14)
            .frame(maxWidth: .infinity)
            .background(.black, in: RoundedRectangle(cornerRadius: 36))
        }
    }
}
#endif
