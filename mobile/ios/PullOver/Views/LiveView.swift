import PullOverCore
import SwiftUI

/// The Live tab. One job: during a drive it is the warning screen, with the
/// same words, shapes and colours as the dash. Before a drive it starts one.
struct LiveView: View {
    @Environment(DriveSession.self) private var session
    let onPair: () -> Void
    @State private var showDetails = false

    var body: some View {
        Group {
            if session.isActive {
                WarningBoard(screen: session.screen, chips: session.sourceChips) {
                    HStack(spacing: Space.s12) {
                        Button(session.isDemo ? "End demo" : "End drive") {
                            session.stop()
                        }
                        .accessibilityLabel(session.isDemo ? "End demo drive" : "End drive")
                        Button("Details") {
                            showDetails = true
                        }
                        .accessibilityHint("Shows the raw data from the car computer")
                    }
                    // The buttons are already large; very large text sizes
                    // would only take room from the warning.
                    .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                }
            } else {
                IdleView(onPair: onPair)
            }
        }
        .sheet(isPresented: $showDetails) {
            DetailsSheet()
        }
        .onChange(of: session.display.isLiveSiren) { _, isSiren in
            // Nothing covers the siren alert, and it arrives as a cut.
            guard isSiren, showDetails else { return }
            var cut = Transaction()
            cut.disablesAnimations = true
            withTransaction(cut) { showDetails = false }
        }
        .onChange(of: session.isActive, initial: true) { _, active in
            if !active { showDetails = false }
            #if DEBUG
            if active, DebugLaunch.has("-po-details") { showDetails = true }
            #endif
        }
    }
}

/// Before a drive: brand colours, one primary button.
private struct IdleView: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Environment(\.colorScheme) private var scheme
    let onPair: () -> Void
    @State private var replay: DemoReplay?

    var body: some View {
        let theme = BrandTheme(scheme)
        let paired = model.pairing != nil
        ScrollView {
            VStack(spacing: 0) {
                BrandHeader(
                    title: paired ? ["Ready", "to drive"] : ["Pair with", "your car"],
                    lede: "This phone shows what the dash shows.",
                    titleFont: .poDisplayL
                ) {
                    StatusPill(text: paired ? "Paired" : "Not paired", isOn: paired)
                }

                VStack(spacing: Space.cardGap + HardShadow.rest.height) {
                    if session.demoFinished {
                        NoticeBox(heading: "Demo drive finished") {
                            Text("That was a replay, not live data.")
                        }
                    }
                    carCard.entrance(0)
                    if let replay {
                        demoCard(replay).entrance(1)
                    }
                    Text(Presenter.advisoryLong)
                        .font(.poSmall)
                        .foregroundStyle(theme.text)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: .infinity)
                }
                .padding(.leading, Space.page)
                .padding(.trailing, Space.page + HardShadow.rest.width)
                .padding(.top, Space.s24)
                .padding(.bottom, Space.s32)
            }
        }
        .brandGround(statusStrip: true)
        .task { replay = replay ?? model.loadDemoReplay() }
    }

    @ViewBuilder private var carCard: some View {
        PosterCard {
            if let pairing = model.pairing {
                Text("Your car").cardHeading()
                FactRow(name: "Address", value: pairing.displayAddress)
                Button("Start drive") {
                    session.startLive(pairing)
                }
                .buttonStyle(PosterButtonStyle(minHeight: Space.tapDriving))
                .padding(.top, Space.s4)
            } else {
                Text("No car yet").cardHeading()
                Text("Scan the code on the dash.")
                    .font(.poBody)
                Button("Pair with a car", action: onPair)
                    .buttonStyle(PosterButtonStyle(minHeight: Space.tapDriving))
                    .padding(.top, Space.s4)
            }
        }
    }

    private func demoCard(_ replay: DemoReplay) -> some View {
        PosterCard {
            Text("Demo drive").cardHeading()
            SourceChipRow(chips: Presenter.sourceChips(source: .replay, placeholder: replay.isPlaceholder, recordedRun: true))
            Text(replay.isPlaceholder ? "A replay you can watch without a car." : DemoDrive.origin)
                .font(.poBody)
            Button("Play demo drive") {
                session.startDemo(replay)
            }
            .buttonStyle(PosterButtonStyle(kind: .paper))
            .padding(.top, Space.s4)
            .accessibilityHint(replay.isPlaceholder
                ? "Plays placeholder data, not a QNX run. It is labelled REPLAY on every screen."
                : "Plays a recorded QNX run. It is labelled REPLAY on every screen.")
        }
    }
}

/// The raw facts from the car computer. Opened by hand, never needed to read a warning.
private struct DetailsSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let theme = BrandTheme(scheme)
        ScrollView {
            VStack(alignment: .leading, spacing: Space.cardGap + HardShadow.rest.height) {
                HStack(alignment: .top) {
                    DisplayText("Details")
                    Spacer(minLength: Space.s12)
                    Button("Close") { dismiss() }
                        .font(.poBodyStrong)
                        .frame(minWidth: Space.tap, minHeight: Space.tap)
                }
                .foregroundStyle(theme.text)

                if !session.sourceChips.isEmpty {
                    SourceChipRow(chips: session.sourceChips)
                }

                if let object = session.display.liveObject {
                    PosterCard {
                        Text("From the car").cardHeading()
                        ForEach(Presenter.details(object, replay: session.isDemo), id: \.self) { fact in
                            FactRow(name: fact.name, value: fact.value)
                        }
                    }
                } else {
                    NoticeBox(heading: session.screen.word) {
                        Text(session.screen.line)
                        if let reminder = session.screen.reminder { Text(reminder) }
                    }
                }

                if case .live(let pairing) = session.mode {
                    PosterCard {
                        Text("Link").cardHeading()
                        FactRow(name: "Address", value: pairing.displayAddress)
                    }
                }

                if session.isDemo, !session.isPlaceholder {
                    PosterCard {
                        Text("Replay source").cardHeading()
                        ForEach(DemoDrive.facts, id: \.self) { fact in
                            FactRow(name: fact.name, value: fact.value)
                        }
                    }
                }
            }
            .padding(.leading, Space.page)
            .padding(.trailing, Space.page + HardShadow.rest.width)
            .padding(.vertical, Space.s24)
        }
        .brandGround()
        .presentationDetents([.medium, .large])
    }
}
