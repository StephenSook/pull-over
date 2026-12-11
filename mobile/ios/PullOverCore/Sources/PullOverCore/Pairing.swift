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
//
// Only http(s) addresses on this phone or on a private or link-local network
// are accepted (PrivateNetwork below). A warning display must not be pointed
// at a host on the open internet by a link, a QR code or a typing slip.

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

/// Why a pairing address was refused.
public enum PairingProblem: Error, Sendable, Equatable {
    /// Not an http(s) address at all.
    case notAnAddress
    /// A well-formed address whose host is not this phone or a private or
    /// link-local network address. `address` is host:port, for display.
    case notPrivate(address: String)
}

/// Which hosts a car address may name: this phone, a private network or a
/// link-local address. The same rule as the dash (web/dash/src/config.ts),
/// narrowed to fd00::/8 for IPv6 unique local addresses and widened by
/// `.local` (mDNS) names, which only resolve on the local link.
public enum PrivateNetwork {
    public static func accepts(host raw: String) -> Bool {
        var host = raw.lowercased()
        if host.hasPrefix("["), host.hasSuffix("]") {
            host = String(host.dropFirst().dropLast())
        }
        if host == "localhost" { return true }
        if host.contains(":") { return acceptsIPv6(host) }
        if let v4 = ipv4(host) {
            let (a, b) = (v4[0], v4[1])
            return a == 127 // this phone
                || a == 10 // private
                || (a == 172 && (16...31).contains(b)) // private
                || (a == 192 && b == 168) // private
                || (a == 169 && b == 254) // link-local
        }
        return isLocalName(host)
    }

    /// A strict dotted quad: four decimal parts, 0 to 255, no leading zeros.
    /// Short or octal-looking forms ("127.1", "010.0.0.1") are not accepted,
    /// because the system resolver reads them as other addresses.
    static func ipv4(_ host: String) -> [Int]? {
        let parts = host.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return nil }
        var numbers: [Int] = []
        for part in parts {
            guard (1...3).contains(part.count),
                  part.unicodeScalars.allSatisfy({ ("0"..."9").contains($0) }),
                  part.count == 1 || part.first != "0",
                  let number = Int(part), number <= 255
            else { return nil }
            numbers.append(number)
        }
        return numbers
    }

    /// ::1, fe80::/10 (link-local) and fd00::/8 (unique local).
    static func acceptsIPv6(_ host: String) -> Bool {
        // A zone id ("fe80::1%en0") names the interface, not the address.
        let literal = host.split(separator: "%", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? host
        var address = in6_addr()
        guard inet_pton(AF_INET6, literal, &address) == 1 else { return false }
        let bytes = withUnsafeBytes(of: &address) { Array($0) }
        guard bytes.count == 16 else { return false }
        if bytes[0..<15].allSatisfy({ $0 == 0 }), bytes[15] == 1 { return true } // this phone
        if bytes[0] == 0xfe, bytes[1] & 0xc0 == 0x80 { return true } // link-local
        return bytes[0] == 0xfd // unique local
    }

    /// name.local, with plain host name labels.
    static func isLocalName(_ host: String) -> Bool {
        guard host.hasSuffix(".local"), host.utf8.count <= 253 else { return false }
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2 else { return false }
        return labels.allSatisfy { label in
            (1...63).contains(label.utf8.count)
                && label.first != "-" && label.last != "-"
                && label.unicodeScalars.allSatisfy { ("a"..."z").contains($0) || ("0"..."9").contains($0) || $0 == "-" }
        }
    }
}

public enum PairingParser {
    /// Parses a pairing address and an optional separately typed code.
    /// A code inside `text` wins over `typedCode`. Nil when `check` refuses it.
    public static func parse(_ text: String, typedCode: String? = nil) -> PairingInfo? {
        try? check(text, typedCode: typedCode).get()
    }

    /// A saved pairing is checked again when it is loaded, so an address
    /// saved before this rule, or an edited store, can not get around it.
    public static func recheck(_ saved: PairingInfo) -> PairingInfo? {
        guard let info = parse(saved.baseURL.absoluteString, typedCode: saved.code), info.baseURL == saved.baseURL else { return nil }
        return info
    }

    /// As `parse`, and says why an address was refused.
    public static func check(_ text: String, typedCode: String? = nil) -> Result<PairingInfo, PairingProblem> {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return .failure(.notAnAddress) }

        if trimmed.hasPrefix("{") {
            guard let data = trimmed.data(using: .utf8),
                  let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let url = object["url"] as? String
            else { return .failure(.notAnAddress) }
            return build(address: url, code: (object["code"] as? String) ?? typedCode)
        }

        if trimmed.lowercased().hasPrefix("pullover:") {
            guard let components = URLComponents(string: trimmed),
                  components.host == "pair" || components.path == "pair" || components.path == "/pair",
                  let url = components.queryItems?.first(where: { $0.name == "url" })?.value
            else { return .failure(.notAnAddress) }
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

    private static func build(address: String, code: String?) -> Result<PairingInfo, PairingProblem> {
        var text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !text.contains(" ") else { return .failure(.notAnAddress) }
        if !text.contains("://") {
            text = "http://" + text
        }
        guard var components = URLComponents(string: text),
              let scheme = components.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil
        else { return .failure(.notAnAddress) }

        let codeInURL = components.queryItems?.first(where: { $0.name == "pair" || $0.name == "code" })?.value
        var base = URLComponents()
        base.scheme = scheme
        base.host = host
        if let port = components.port {
            guard (1...65535).contains(port) else { return .failure(.notAnAddress) }
            base.port = port
        } else {
            base.port = PairingInfo.defaultPort
        }
        components = base
        guard let url = components.url else { return .failure(.notAnAddress) }
        let info = PairingInfo(baseURL: url, code: normalizedCode(codeInURL ?? code))
        guard PrivateNetwork.accepts(host: host) else {
            return .failure(.notPrivate(address: info.displayAddress))
        }
        return .success(info)
    }
}
