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
    @State private var checking = false
    @State private var result: CheckResult?
    @State private var candidate: PairingInfo?
    @State private var cameFromLink = false

    private static let resultID = "result"

    enum CheckResult: Equatable {
        case paired(String)
        case invalid
        /// The address, for display. It is not this phone or a private network.
        case notPrivate(String)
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
                    Button("Cancel") { dismiss() }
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
                        fill(from: scanned)
                        Task { await check() }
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
                    TextField("192.168.1.20:8080", text: $address)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .textContentType(.URL)
                        .textFieldStyle(PosterFieldStyle())
                        .accessibilityLabel("Car address")
                    TextField("Code, if the dash shows one", text: $code)
                        .textInputAutocapitalization(.characters)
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
                        Task { await check() }
                    }
                    .buttonStyle(PosterButtonStyle())
                    .disabled(address.trimmingCharacters(in: .whitespaces).isEmpty || checking)
                }

                NoticeBox(heading: "No pairing password") {
                    Text("Protocol v1 has no pairing check. Anyone on this network can read the state.")
                }

                Text("The phone only reads from the car. It never controls the warning.")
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
        .onAppear {
            if let prefill {
                cameFromLink = true
                fill(from: prefill)
            }
            #if DEBUG
            if DebugLaunch.has("-po-check") { Task { await check() } }
            #endif
        }
    }

    @ViewBuilder private func resultView(_ result: CheckResult) -> some View {
        switch result {
        case .paired(let text):
            NoticeBox(heading: "Paired") {
                Text(text)
            }
        case .invalid:
            NoticeBox(heading: "Not an address") {
                Text("Use an address like 192.168.1.20:8080.")
            }
        case .notPrivate(let shown):
            NoticeBox(heading: "Not a private address") {
                Text("\(shown) is refused. Only this phone or a private network address is accepted, like 192.168.1.20:8080.")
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
            address = info.displayAddress
            code = info.code ?? ""
        case .failure(.notPrivate(let shown)):
            // Show what the link or code asked for, and that it is refused.
            address = shown
            code = ""
            candidate = nil
            result = .notPrivate(shown)
        case .failure(.notAnAddress):
            address = text
        }
    }

    private func check() async {
        let info: PairingInfo
        switch PairingParser.check(address, typedCode: code) {
        case .success(let checked):
            info = checked
        case .failure(.notPrivate(let shown)):
            result = .notPrivate(shown)
            candidate = nil
            return
        case .failure(.notAnAddress):
            result = .invalid
            candidate = nil
            return
        }
        candidate = info
        checking = true
        result = nil
        let health = await BridgeRequests(pairing: info).health()
        checking = false
        switch health {
        case .success(let reply):
            model.savePairing(info)
            let codeText = info.code.map { " Code \($0)." } ?? ""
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
