import PullOverCore
import SwiftUI

struct PairingView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    /// Text from a pairing link or QR code, filled in for the driver to confirm.
    let prefill: String?

    @State private var address = ""
    @State private var code = ""
    @State private var checking = false
    @State private var result: CheckResult?
    @State private var candidate: PairingInfo?

    enum CheckResult: Equatable {
        case paired(String)
        case invalid
        case noAnswer(String)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    QRScanPanel { scanned in
                        fill(from: scanned)
                        Task { await check() }
                    }
                    .frame(height: 240)
                    .listRowInsets(EdgeInsets())
                } header: {
                    Text("Scan the code on the dash")
                }

                Section("Or type it") {
                    TextField("Address, like 192.168.1.20:8080", text: $address)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .textContentType(.URL)
                    TextField("Pairing code from the dash", text: $code)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                }

                Section {
                    Button {
                        Task { await check() }
                    } label: {
                        HStack {
                            Text("Check and pair")
                            if checking {
                                Spacer()
                                ProgressView()
                            }
                        }
                    }
                    .disabled(address.trimmingCharacters(in: .whitespaces).isEmpty || checking)

                    if let result {
                        resultView(result)
                    }
                } footer: {
                    Text("The phone only reads from the car computer. It never controls the warning.")
                }
            }
            .navigationTitle("Pair with a car")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
            }
            .onAppear {
                if let prefill { fill(from: prefill) }
            }
        }
    }

    @ViewBuilder private func resultView(_ result: CheckResult) -> some View {
        switch result {
        case .paired(let text):
            Label(text, systemImage: "checkmark.circle.fill")
                .foregroundStyle(ToneStyle.color("calm"))
            Button("Done") { dismiss() }
                .bold()
        case .invalid:
            Label("That address is not valid", systemImage: "exclamationmark.triangle.fill")
                .foregroundStyle(ToneStyle.color("fault"))
        case .noAnswer(let text):
            Label(text, systemImage: "antenna.radiowaves.left.and.right.slash")
                .foregroundStyle(ToneStyle.color("caution"))
            if let candidate {
                Button("Pair anyway") {
                    model.savePairing(candidate)
                    dismiss()
                }
            }
        }
    }

    private func fill(from text: String) {
        guard let info = PairingParser.parse(text) else {
            address = text
            return
        }
        address = info.displayAddress
        code = info.code ?? ""
    }

    private func check() async {
        guard let info = PairingParser.parse(address, typedCode: code) else {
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
            result = .paired("Paired with \(info.displayAddress). Car computer up \(Presenter.duration(ms: reply.uptimeMs)).\(codeText)")
        case .failure(.unreachable):
            result = .noAnswer("No answer from \(info.displayAddress)")
        case .failure(.problem(.unsupportedVersion(let v))):
            result = .noAnswer("The car computer speaks protocol version \(v), this app speaks 1")
        case .failure(.problem(.unexpectedStatus(let status))):
            result = .noAnswer("The car computer answered HTTP \(status)")
        case .failure(.problem(.malformedReply)):
            result = .noAnswer("The car computer's answer was not understood")
        }
    }
}
