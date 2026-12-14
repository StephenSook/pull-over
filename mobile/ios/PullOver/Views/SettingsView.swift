import PullOverCore
import SwiftUI
import UserNotifications

/// Settings are requests. The car computer decides and may refuse, and the
/// answer is shown as it came back.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Environment(\.colorScheme) private var scheme
    let onPair: () -> Void

    @State private var requestedSide: PullOverSide = .right
    @State private var sending = false
    @State private var answer: SettingsAnswer?
    @State private var confirmForget = false
    @State private var notificationText = "Checking"

    var body: some View {
        let theme = BrandTheme(scheme)
        ScrollViewReader { scroller in
        ScrollView {
            VStack(spacing: 0) {
                BrandHeader(title: ["Settings"])
                VStack(spacing: Space.cardGap + HardShadow.rest.height) {
                    sideCard.entrance(0)
                    carCard.entrance(1)
                    alertsCard.entrance(2)
                    privacyCard.entrance(3)
                    VStack(alignment: .leading, spacing: Space.s8) {
                        Text(Presenter.advisoryLong)
                        Text("The car decides every warning. This phone is a second sense and is never on the safety path.")
                        Text("iOS pauses apps soon after they leave the screen. Keep Pull Over open on a mount during a drive.")
                    }
                    .font(.poSmall)
                    .foregroundStyle(theme.text)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.leading, Space.page)
                .padding(.trailing, Space.page + HardShadow.rest.width)
                .padding(.top, Space.s24)
                .padding(.bottom, Space.s32)
            }
        }
        .onChange(of: answer) { _, new in
            // Bring the car's answer into view. A cut, no scroll animation.
            if new != nil { scroller.scrollTo(Self.answerID, anchor: .center) }
        }
        }
        .brandGround(statusStrip: true)
        .sourceChips(session.sourceChips)
        .task {
            await session.notifier.refreshStatus()
            notificationText = Self.describe(session.notifier.status)
            #if DEBUG
            if let side = DebugLaunch.value("-po-send-side").flatMap(PullOverSide.init(rawValue:)) {
                requestedSide = side
                try? await Task.sleep(for: .milliseconds(DebugLaunch.value("-po-send-after-ms").flatMap(Int.init) ?? 0))
                await send()
            }
            #endif
        }
        .onChange(of: session.display.isLiveSiren) { _, isSiren in
            if isSiren { confirmForget = false }
        }
    }

    private static let answerID = "answer"

    // MARK: Cards

    private var sideCard: some View {
        PosterCard {
            Text("Pull over side").cardHeading()
            FactRow(name: "The car says", value: carSide)
            SideChoice(side: $requestedSide)
                .disabled(!canSend || sending)
            Button(sending ? "Sending" : "Send request") {
                Task { await send() }
            }
            .buttonStyle(PosterButtonStyle())
            .disabled(!canSend || sending)
            if let answer {
                AnswerNotice(answer: answer)
                    .id(Self.answerID)
            }
            if session.isDemo {
                Text("Requests go to the car, not to a demo drive.").font(.poSmall)
            } else if !canSend {
                Text(PairingInfo.settingsCodeNeeded).font(.poSmall)
            }
        }
    }

    private var carCard: some View {
        PosterCard {
            Text("Car").cardHeading()
            if let pairing = model.pairing {
                FactRow(name: "Address", value: pairing.displayAddress)
                FactRow(name: "Pairing code", value: pairing.code == nil ? "None" : "Set")
                Button("Pair with another car", action: onPair)
                    .buttonStyle(PosterButtonStyle(kind: .paper))
                Button("Forget this car") { confirmForget = true }
                    .buttonStyle(PosterButtonStyle(kind: .dashed))
                    .confirmationDialog("Forget \(pairing.displayAddress)?", isPresented: $confirmForget, titleVisibility: .visible) {
                        Button("Forget", role: .destructive) { model.forgetPairing() }
                    }
            } else {
                StatusPill(text: "Not paired", isOn: false)
                Button("Pair with a car", action: onPair)
                    .buttonStyle(PosterButtonStyle(kind: .paper))
            }
        }
    }

    private var alertsCard: some View {
        PosterCard {
            Text("Alerts on this phone").cardHeading()
            pillRow("Haptics", text: session.haptics.isSupported ? "Strong pattern" : "Not on this device", isOn: session.haptics.isSupported)
            pillRow("Notifications", text: notificationText, isOn: notificationText == "Allowed")
            pillRow("Live Activity", text: session.activity.areEnabled ? "On" : "Off in iOS Settings", isOn: session.activity.areEnabled)
            Button("Feel the siren pattern") { session.haptics.preview() }
                .buttonStyle(PosterButtonStyle(kind: .paper))
                .disabled(!session.haptics.isSupported || session.display.isLiveSiren)
        }
    }

    private var privacyCard: some View {
        PosterCard {
            Text("Privacy").cardHeading()
            Text(AppLinks.privacySummary)
                .font(.poBody)
            Link("Privacy policy", destination: AppLinks.privacyPolicy)
                .buttonStyle(PosterButtonStyle(kind: .paper))
                .accessibilityHint("Opens the privacy policy in Safari")
            Link("Get help", destination: AppLinks.support)
                .buttonStyle(PosterButtonStyle(kind: .dashed))
                .accessibilityHint("Opens the support page in Safari")
        }
    }

    private func pillRow(_ name: String, text: String, isOn: Bool) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Space.s12) {
                Text(name).font(.poSmall)
                Spacer(minLength: Space.s8)
                StatusPill(text: text, isOn: isOn)
            }
            VStack(alignment: .leading, spacing: Space.s4) {
                Text(name).font(.poSmall)
                StatusPill(text: text, isOn: isOn)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(name): \(text)")
    }

    // MARK: Helpers

    private var carSide: String {
        guard case .live = session.mode, let side = session.display.liveObject?.side else {
            return "Not known now"
        }
        return side.rawValue.capitalized
    }

    private var canSend: Bool {
        guard model.pairing?.code != nil else { return false }
        return !session.isDemo
    }

    private func send() async {
        guard canSend, let pairing = model.pairing else { return }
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

/// Left or right, with the block arrow for the side to pull over to. The
/// chosen side is solid; the other is a dashed outline.
private struct SideChoice: View {
    @Binding var side: PullOverSide
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(spacing: Space.s12) {
            option(.left)
            option(.right)
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Side to ask for")
    }

    private func option(_ value: PullOverSide) -> some View {
        let theme = BrandTheme(scheme)
        let selected = side == value
        let ink = selected ? theme.card : theme.text
        let shape = RoundedRectangle(cornerRadius: Radius.button)
        return Button {
            side = value
        } label: {
            VStack(spacing: Space.s4) {
                StateShapeView(name: value == .left ? "arrow-left" : "arrow-right", color: ink)
                    .frame(width: 44, height: 44)
                Text(value == .left ? "Left" : "Right")
                    .font(.poButton)
                    .textCase(.uppercase)
            }
            .foregroundStyle(ink)
            .frame(maxWidth: .infinity, minHeight: 96)
            .padding(.vertical, Space.s8)
            .background(selected ? theme.text : Color.clear, in: shape)
            .overlay {
                if selected {
                    shape.strokeBorder(theme.text, lineWidth: Stroke.solid)
                } else {
                    shape.strokeBorder(theme.text, style: StrokeStyle(lineWidth: Stroke.dashed, dash: Stroke.dashPattern))
                }
            }
            .contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(value == .left ? "Left" : "Right")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

/// The car computer's answer to a request, refusals included.
private struct AnswerNotice: View {
    let answer: SettingsAnswer

    var body: some View {
        NoticeBox(heading: heading) {
            Text(detail)
        }
        .accessibilityLabel("Answer from the car: \(heading). \(detail)")
    }

    private var heading: String {
        switch answer {
        case .accepted: "Accepted"
        case .unexpectedStatus(429): "Busy"
        case .refused, .pairingCodeNeeded, .unexpectedStatus(401), .unexpectedStatus(403): "Refused"
        case .unexpectedStatus, .malformedReply, .replyTooLarge: "No clear answer"
        case .unreachable: "Car not reached"
        }
    }

    private var detail: String {
        switch answer {
        case .pairingCodeNeeded: PairingInfo.settingsCodeNeeded
        case .accepted(let reason): reason ?? "The car took the request."
        case .refused(let reason): reason ?? "The car gave no reason."
        case .unexpectedStatus(401): "Wrong or missing pairing code"
        case .unexpectedStatus(403): "This car has no pairing code set"
        case .unexpectedStatus(429): "The car is busy. Try again in a second."
        case .unexpectedStatus(let code): "The car computer answered HTTP \(code)."
        case .malformedReply: "The reply was not understood."
        case .replyTooLarge: "The reply was too large, so it was not read."
        case .unreachable: "Could not reach the car computer."
        }
    }
}
