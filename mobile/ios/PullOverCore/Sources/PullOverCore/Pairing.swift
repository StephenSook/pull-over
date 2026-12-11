import Foundation

public struct PairingInfo: Sendable, Equatable, Codable {
    public static let defaultPort = 8090
    public static let settingsCodeNeeded = "Pair with the code on the car screen to change settings"

    /// Scheme, host and port only, for example http://192.168.1.20:8090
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
    case notAnAddress
    case httpOnly
    case invalidCode
    /// A well-formed address whose host is not this phone or a private or
    /// link-local network address. `address` is host:port, for display.
    case notPrivate(address: String)

    public var reasonID: String {
        switch self {
        case .notAnAddress: "invalid_address"
        case .httpOnly: "http_only"
        case .notPrivate: "host_not_allowed"
        case .invalidCode: "invalid_code"
        }
    }

    public var message: String {
        switch self {
        case .notAnAddress: "Enter a valid car address without a user name or password."
        case .httpOnly: "Use HTTP. The bridge serves no TLS."
        case .notPrivate: "Use a loopback, private, link-local or .local address."
        case .invalidCode: "Use one pairing code of 1 to 32 letters, digits or hyphens."
        }
    }
}

/// Which hosts a car address may name: this phone, a private network or a
/// link-local address, or a name ending in `.local`.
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

    /// ::1, fe80::/10 (link-local) and fc00::/7 (unique local).
    static func acceptsIPv6(_ host: String) -> Bool {
        // A zone id ("fe80::1%en0") names the interface, not the address.
        let literal = host.split(separator: "%", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? host
        var address = in6_addr()
        guard inet_pton(AF_INET6, literal, &address) == 1 else { return false }
        let bytes = withUnsafeBytes(of: &address) { Array($0) }
        guard bytes.count == 16 else { return false }
        if bytes[0..<15].allSatisfy({ $0 == 0 }), bytes[15] == 1 { return true } // this phone
        if bytes[0] == 0xfe, bytes[1] & 0xc0 == 0x80 { return true } // link-local
        return bytes[0] & 0xfe == 0xfc // unique local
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

    /// Read a QR, a pairing link or a typed car address.
    public static func check(_ text: String, typedCode: String? = nil) -> Result<PairingInfo, PairingProblem> {
        var address = text.trimmingCharacters(in: .whitespacesAndNewlines)
        var codes: [String?] = []
        if address.lowercased().hasPrefix("pullover:") {
            guard let link = URLComponents(string: address),
                  link.host == "pair", link.user == nil, link.password == nil, link.port == nil,
                  link.path.isEmpty, let query = link.queryItems
            else { return .failure(.notAnAddress) }
            let urls = query.filter { $0.name == "url" }
            guard urls.count == 1, let nested = urls.first?.value, nested.contains("://") else {
                return .failure(.notAnAddress)
            }
            address = nested
            codes = query.filter { $0.name == "code" }.map(\.value)
            guard codes.count == 1 else { return .failure(.invalidCode) }
        } else if !address.contains("://") && !address.contains(where: { "/?#".contains($0) }) {
            // The address field also accepts a typed host or host:port.
            address = "http://" + address
        }

        guard let parts = URLComponents(string: address), let scheme = parts.scheme else {
            return .failure(.notAnAddress)
        }
        guard scheme.lowercased() == "http" else { return .failure(.httpOnly) }
        guard address.lowercased().hasPrefix("http://"),
              !address.utf8.contains(where: { $0 <= 32 || $0 == 92 }),
              let encodedHost = parts.percentEncodedHost, !encodedHost.isEmpty, !encodedHost.contains("%"),
              parts.user == nil, parts.password == nil
        else { return .failure(.notAnAddress) }
        let authority = address.dropFirst(7).prefix(while: { !"/?#".contains($0) })
        guard authority.last != ":" else { return .failure(.notAnAddress) }

        let port = parts.port ?? PairingInfo.defaultPort
        guard (1...65535).contains(port) else { return .failure(.notAnAddress) }
        var base = URLComponents()
        base.scheme = "http"
        base.percentEncodedHost = encodedHost.lowercased()
        base.port = port
        base.percentEncodedPath = String(parts.percentEncodedPath.reversed().drop(while: { $0 == "/" }).reversed())
        guard let url = base.url else { return .failure(.notAnAddress) }
        let info = PairingInfo(baseURL: url, code: nil)
        guard PrivateNetwork.accepts(host: encodedHost) else {
            return .failure(.notPrivate(address: info.displayAddress))
        }

        codes.append(contentsOf: (parts.queryItems ?? []).filter { $0.name == "pair" }.map(\.value))
        if codes.count > 1 { return .failure(.invalidCode) }
        let code = codes.isEmpty ? typedCode.flatMap { $0.isEmpty ? nil : $0 } : (codes[0] ?? "")
        if let code, !isValidCode(code) { return .failure(.invalidCode) }
        return .success(PairingInfo(baseURL: url, code: code))
    }

    public static func isValidCode(_ code: String) -> Bool {
        (1...32).contains(code.utf8.count) && code.utf8.allSatisfy {
            (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45
        }
    }
}
