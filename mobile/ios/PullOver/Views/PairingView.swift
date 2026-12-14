import PullOverCore
import SwiftUI

/// Pairing: scan the code on the dash, or type the address. A pairing link
/// only fills this screen in; the driver confirms it here.
struct PairingView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var scheme

    /// Text from a pairing link or QR code, filled in for the driver to confirm.
    let prefill: String?

    @State private var address = ""
    @State private var code = ""
    @State private var healthCheck = PendingRequest<Result<HealthInfo, HealthCheckFailure>>()
    private var checking: Bool { healthCheck.isRunning }
    @State private var result: CheckResult?
    @State private var candidate: PairingInfo?
    @State private var cameFromLink = false

    private static let resultID = "result"

    enum CheckResult: Equatable {
        case paired(String)
        case refused(PairingProblem)
        case noAnswer(String)
    }

    var body: some View {
        let theme = BrandTheme(scheme)
        ScrollViewReader { scroller in
        ScrollView {
            VStack(alignment: .leading, spacing: Space.cardGap + HardShadow.rest.height) {
                HStack(alignment: .top) {
                    DisplayText("Pair with", "a car")
                    Spacer(minLength: Space.s12)
                    Button("Cancel") {
                        healthCheck.cancel()
                        dismiss()
                    }
                        .font(.poBodyStrong)
                        .frame(minWidth: Space.tap, minHeight: Space.tap)
                }
                .foregroundStyle(theme.text)

                if cameFromLink {
                    NoticeBox(heading: "From a link") {
                        Text("Check the address, then pair.")
                    }
                }

                PosterCard {
                    HStack(spacing: Space.s12) {
                        NumberBadge(number: 1)
                        Text("Scan the code on the dash").cardHeading()
                    }
                    QRScanPanel { scanned in
                        healthCheck.cancel()
                        fill(from: scanned)
                        if !address.isEmpty { check() }
                    }
                    .frame(height: 200)
                    .clipShape(RoundedRectangle(cornerRadius: Radius.button))
                    .overlay(RoundedRectangle(cornerRadius: Radius.button).strokeBorder(theme.border, lineWidth: Stroke.solid))
                }

                PosterCard {
                    HStack(spacing: Space.s12) {
                        NumberBadge(number: 2)
                        Text("Or type the address").cardHeading()
                    }
                    TextField("192.168.1.20:8090", text: $address)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .textContentType(.URL)
                        .textFieldStyle(PosterFieldStyle())
                        .accessibilityLabel("Car address")
                    SecureField("Code, if the dash shows one", text: $code)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .textFieldStyle(PosterFieldStyle())
                        .accessibilityLabel("Pairing code, optional")
                }

                if let result {
                    resultView(result)
                        .id(Self.resultID)
                }

                if case .paired = result {
                    Button("Done") { dismiss() }
                        .buttonStyle(PosterButtonStyle())
                } else {
                    Button(checking ? "Checking" : "Check and pair") {
                        check()
                    }
                    .buttonStyle(PosterButtonStyle())
                    .disabled(address.trimmingCharacters(in: .whitespaces).isEmpty || checking)
                }

                Text("The phone can read without a code. The car controls the warning.")
                    .font(.poSmall)
                    .foregroundStyle(theme.text)
            }
            .padding(.leading, Space.page)
            .padding(.trailing, Space.page + HardShadow.rest.width)
            .padding(.vertical, Space.s24)
        }
        .scrollDismissesKeyboard(.interactively)
        .onChange(of: result) { _, new in
            // Bring the answer into view. A cut, no scroll animation.
            if new != nil { scroller.scrollTo(Self.resultID, anchor: .center) }
        }
        }
        .brandGround()
        .onDisappear { healthCheck.cancel() }
        .onAppear {
            if let prefill {
                cameFromLink = true
                fill(from: prefill)
            }
            #if DEBUG
            if DebugLaunch.has("-po-check") { check() }
            #endif
        }
    }

    @ViewBuilder private func resultView(_ result: CheckResult) -> some View {
        switch result {
        case .paired(let text):
            NoticeBox(heading: "Paired") {
                Text(text)
            }
        case .refused(let problem):
            NoticeBox(heading: "Pairing refused") {
                Text(problem.message)
            }
        case .noAnswer(let text):
            NoticeBox(heading: "No answer") {
                Text(text)
                if let candidate {
                    Button("Pair anyway") {
                        model.savePairing(candidate)
                        dismiss()
                    }
                    .buttonStyle(PosterButtonStyle(kind: .paper))
                    .padding(.top, Space.s4)
                }
            }
            .accessibilityElement(children: .contain)
        }
    }

    private func fill(from text: String) {
        switch PairingParser.check(text) {
        case .success(let info):
            address = info.baseURL.absoluteString
            code = info.code ?? ""
        case .failure(let problem):
            address = ""
            code = ""
            candidate = nil
            result = .refused(problem)
        }
    }

    private func check() {
        let info: PairingInfo
        switch PairingParser.check(address, typedCode: code) {
        case .success(let checked):
            info = checked
        case .failure(let problem):
            result = .refused(problem)
            candidate = nil
            return
        }
        candidate = info
        result = nil
        healthCheck.start {
            await BridgeRequests(pairing: info).health()
        } onReply: { health in
            guard PairingParser.check(self.address, typedCode: self.code) == .success(info) else { return }
            self.finish(health, for: info)
        }
    }

    private func finish(_ health: Result<HealthInfo, HealthCheckFailure>, for info: PairingInfo) {
        switch health {
        case .success(let reply):
            model.savePairing(info)
            let codeText = info.code == nil ? " \(PairingInfo.settingsCodeNeeded)." : ""
            result = .paired("\(info.displayAddress). Car computer up \(Presenter.duration(ms: reply.uptimeMs)).\(codeText)")
        case .failure(.unreachable):
            result = .noAnswer("Nothing at \(info.displayAddress).")
        case .failure(.problem(.unsupportedVersion(let v))):
            result = .noAnswer("The car speaks protocol version \(v). This app speaks 1.")
        case .failure(.problem(.unexpectedStatus(let status))):
            result = .noAnswer("The car computer answered HTTP \(status).")
        case .failure(.problem(.malformedReply)):
            result = .noAnswer("The car computer's answer was not understood.")
        case .failure(.problem(.replyTooLarge)):
            result = .noAnswer("The answer from \(info.displayAddress) was too large, so it was not read.")
        }
    }
}
