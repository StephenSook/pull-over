import PullOverCore
import SwiftUI
import UserNotifications

struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    let onPair: () -> Void

    @State private var requestedSide: PullOverSide = .right
    @State private var sending = false
    @State private var answer: SettingsAnswer?
    @State private var confirmForget = false
    @State private var notificationText = "Checking"

    var body: some View {
        NavigationStack {
            Form {
                sideSection
                carSection
                alertsSection
                Section("About") {
                    Text("Prototype, not for real-world use. The car computer decides every warning. This phone is a second sense and is never on the safety path.")
                    Text("iOS pauses apps soon after they leave the screen. Keep Pull Over open on a mount during a drive.")
                }
                .font(.footnote)
            }
            .navigationTitle("Settings")
            .sourceBanner(session.sourceLabel, note: session.sourceNote)
            .task {
                await session.notifier.refreshStatus()
                notificationText = Self.describe(session.notifier.status)
            }
        }
    }

    // MARK: Sections

    private var sideSection: some View {
        Section {
            LabeledContent("The car says", value: carSide)
            Picker("Ask for", selection: $requestedSide) {
                Text("Right").tag(PullOverSide.right)
                Text("Left").tag(PullOverSide.left)
            }
            .pickerStyle(.segmented)
            Button {
                Task { await send() }
            } label: {
                HStack {
                    Text("Send request")
                    if sending {
                        Spacer()
                        ProgressView()
                    }
                }
            }
            .disabled(!canSend || sending)
            if let answer {
                AnswerRow(answer: answer)
            }
        } header: {
            Text("Pull over side")
        } footer: {
            Text(session.isDemo
                ? "Requests go to the car computer, not to a demo drive."
                : "A request, not a command. The car computer decides and may refuse, for example during a warning.")
        }
    }

    private var carSection: some View {
        Section("Car") {
            if let pairing = model.pairing {
                LabeledContent("Address", value: pairing.displayAddress)
                LabeledContent("Pairing code", value: pairing.code ?? "None")
                Button("Pair with another car", action: onPair)
                Button("Forget this car", role: .destructive) { confirmForget = true }
                    .confirmationDialog("Forget \(pairing.displayAddress)?", isPresented: $confirmForget, titleVisibility: .visible) {
                        Button("Forget", role: .destructive) { model.forgetPairing() }
                    }
            } else {
                Button("Pair with a car", action: onPair)
            }
        }
    }

    private var alertsSection: some View {
        Section {
            LabeledContent("Haptics", value: session.haptics.isSupported ? "Strong pattern" : "Not on this device")
            Button("Feel the siren pattern") { session.haptics.preview() }
                .disabled(!session.haptics.isSupported || session.display.isLiveSiren)
            LabeledContent("Notifications", value: notificationText)
            LabeledContent("Live Activity", value: session.activity.areEnabled ? "On" : "Off in iOS Settings")
        } header: {
            Text("Alerts on this phone")
        }
    }

    // MARK: Helpers

    private var carSide: String {
        guard case .live = session.mode, let side = session.display.liveObject?.side else {
            return "Not known now"
        }
        return side.rawValue.capitalized
    }

    private var canSend: Bool {
        guard model.pairing != nil else { return false }
        return !session.isDemo
    }

    private func send() async {
        guard let pairing = model.pairing else { return }
        sending = true
        answer = nil
        answer = await BridgeRequests(pairing: pairing).requestSide(requestedSide)
        sending = false
    }

    private static func describe(_ status: UNAuthorizationStatus) -> String {
        switch status {
        case .authorized, .provisional, .ephemeral: "Allowed"
        case .denied: "Off in iOS Settings"
        case .notDetermined: "Asked at the first drive"
        @unknown default: "Unknown"
        }
    }
}

private struct AnswerRow: View {
    let answer: SettingsAnswer

    var body: some View {
        Label(text, systemImage: symbol)
            .foregroundStyle(color)
            .accessibilityLabel("Answer from the car computer: \(text)")
    }

    private var text: String {
        switch answer {
        case .accepted(let reason): reason.map { "Accepted: \($0)" } ?? "Accepted"
        case .refused(let reason): reason.map { "Refused: \($0)" } ?? "Refused, no reason given"
        case .unexpectedStatus(let code): "No answer: HTTP \(code)"
        case .malformedReply: "Reply not understood"
        case .unreachable: "Could not reach the car computer"
        }
    }

    private var symbol: String {
        switch answer {
        case .accepted: "checkmark.circle.fill"
        case .refused: "xmark.octagon.fill"
        default: "exclamationmark.triangle.fill"
        }
    }

    private var color: Color {
        switch answer {
        case .accepted: ToneStyle.color("calm")
        case .refused: ToneStyle.color("caution")
        default: ToneStyle.color("fault")
        }
    }
}
