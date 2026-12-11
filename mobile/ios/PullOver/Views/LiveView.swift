import PullOverCore
import SwiftUI

struct LiveView: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    let onPair: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    StateCard(screen: session.screen)

                    if !session.screen.labels.isEmpty {
                        LabelList(labels: session.screen.labels)
                    }

                    if session.demoFinished, !session.isActive {
                        Text("Demo drive finished")
                            .font(.headline)
                    }

                    controls

                    if session.isActive, let object = session.latestObject {
                        DetailsSection(object: object)
                    }

                    Text("Prototype, not for real-world use. The car decides every warning.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .padding()
            }
            .navigationTitle("Pull Over")
            .sourceBanner(session.sourceLabel, note: session.sourceNote)
        }
    }

    @ViewBuilder private var controls: some View {
        VStack(spacing: 12) {
            if session.isActive {
                Button(role: .destructive) {
                    session.stop()
                } label: {
                    Label(session.isDemo ? "End demo drive" : "End drive", systemImage: "stop.fill")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.bordered)
                .controlSize(.large)
            } else {
                if let pairing = model.pairing {
                    Button {
                        session.startLive(pairing)
                    } label: {
                        VStack(spacing: 2) {
                            Label("Start drive", systemImage: "play.fill")
                                .font(.headline)
                            Text(pairing.displayAddress)
                                .font(.caption)
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                } else {
                    Button(action: onPair) {
                        Label("Pair with a car", systemImage: "qrcode.viewfinder")
                            .font(.headline)
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                }

                if let replay = model.loadDemoReplay() {
                    Button {
                        session.startDemo(replay)
                    } label: {
                        VStack(spacing: 2) {
                            Label("Demo drive", systemImage: "play.rectangle")
                                .font(.headline)
                            Text(replay.isPlaceholder ? "REPLAY of placeholder data" : "REPLAY of a recorded QNX run")
                                .font(.caption)
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.large)
                    .accessibilityHint(replay.isPlaceholder
                        ? "Plays placeholder data, not a real QNX run, labelled REPLAY on every screen."
                        : "Plays a recorded QNX run, labelled REPLAY on every screen.")
                }
            }
        }
    }
}

/// The raw facts from the car computer, folded away by default.
private struct DetailsSection: View {
    let object: CarState

    var body: some View {
        DisclosureGroup("Details from the car computer") {
            VStack(alignment: .leading, spacing: 6) {
                row("State", object.state.rawValue)
                row("In state for", Presenter.duration(ms: object.sinceMs))
                row("Side", object.side.rawValue)
                row("Source", object.source.rawValue)
                row("Boot", object.bootID)
                row("Seq", String(object.seq))
                if let procs = object.procs, !procs.isEmpty {
                    row("Processes", procs.sorted { $0.key < $1.key }.map { "\($0.key) \($0.value)" }.joined(separator: ", "))
                }
                if let qnx = object.qnx {
                    row("System", qnx)
                }
            }
            .font(.footnote.monospaced())
            .padding(.top, 6)
        }
        .font(.subheadline)
    }

    private func row(_ name: String, _ value: String) -> some View {
        LabeledContent(name, value: value)
    }
}
