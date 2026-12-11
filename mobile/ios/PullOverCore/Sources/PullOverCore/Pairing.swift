import Foundation

// Pairing: the dash shows a QR code with the bridge address and a short
// pairing code. Protocol v1 has no pairing check on the bridge, so the code
// is stored and shown so the driver can match it to the dash.
//
// Accepted forms (QR content or typed):
//   http://192.168.1.20:8080/?pair=AB12      (canonical QR form)
//   pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8080&code=AB12
//   {"url":"http://192.168.1.20:8080","code":"AB12"}
//   192.168.1.20:8080  or  192.168.1.20      (typed; port defaults to 8080)

public struct PairingInfo: Sendable, Equatable, Codable {
    public static let defaultPort = 8080

    /// Scheme, host and port only, for example http://192.168.1.20:8080
    public var baseURL: URL
    public var code: String?

    public init(baseURL: URL, code: String?) {
        self.baseURL = baseURL
        self.code = code
    }

    public var stateURL: URL { baseURL.appending(path: "state") }
    public var stateJSONURL: URL { baseURL.appending(path: "state.json") }
    public var healthURL: URL { baseURL.appending(path: "health") }
    public var settingsURL: URL { baseURL.appending(path: "settings") }

    /// host:port, for display.
    public var displayAddress: String {
        let host = baseURL.host(percentEncoded: false) ?? "?"
        let shownHost = host.contains(":") ? "[\(host)]" : host
        return "\(shownHost):\(baseURL.port ?? Self.defaultPort)"
    }
}

public enum PairingParser {
    /// Parses a pairing address and an optional separately typed code.
    /// A code inside `text` wins over `typedCode`.
    public static func parse(_ text: String, typedCode: String? = nil) -> PairingInfo? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }

        if trimmed.hasPrefix("{") {
            guard let data = trimmed.data(using: .utf8),
                  let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let url = object["url"] as? String
            else { return nil }
            return build(address: url, code: (object["code"] as? String) ?? typedCode)
        }

        if trimmed.lowercased().hasPrefix("pullover:") {
            guard let components = URLComponents(string: trimmed),
                  components.host == "pair" || components.path == "pair" || components.path == "/pair",
                  let url = components.queryItems?.first(where: { $0.name == "url" })?.value
            else { return nil }
            let code = components.queryItems?.first(where: { $0.name == "code" || $0.name == "pair" })?.value
            return build(address: url, code: code ?? typedCode)
        }

        return build(address: trimmed, code: typedCode)
    }

    /// Codes are 4 to 12 letters or digits, shown upper case.
    public static func normalizedCode(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let code = raw.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        guard (4...12).contains(code.count),
              code.unicodeScalars.allSatisfy({ ("A"..."Z").contains($0) || ("0"..."9").contains($0) })
        else { return nil }
        return code
    }

    private static func build(address: String, code: String?) -> PairingInfo? {
        var text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !text.contains(" ") else { return nil }
        if !text.contains("://") {
            text = "http://" + text
        }
        guard var components = URLComponents(string: text),
              let scheme = components.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil
        else { return nil }

        let codeInURL = components.queryItems?.first(where: { $0.name == "pair" || $0.name == "code" })?.value
        var base = URLComponents()
        base.scheme = scheme
        base.host = host
        if let port = components.port {
            guard (1...65535).contains(port) else { return nil }
            base.port = port
        } else {
            base.port = PairingInfo.defaultPort
        }
        components = base
        guard let url = components.url else { return nil }
        return PairingInfo(baseURL: url, code: normalizedCode(codeInURL ?? code))
    }
}
