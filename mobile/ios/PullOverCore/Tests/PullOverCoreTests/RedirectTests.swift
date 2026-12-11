#if canImport(Darwin)
import Foundation
import Testing
@testable import PullOverCore

/// A real HTTP server on 127.0.0.1, on a port the system picks. It answers
/// every request with a redirect status and a Location on another host, and
/// records the request lines it saw.
final class LocalRedirectServer: @unchecked Sendable {
    let port: Int
    private let listener: Int32
    private let seen = Seen()

    private final class Seen: @unchecked Sendable {
        private let lock = NSLock()
        private var lines: [String] = []
        func append(_ line: String) { lock.withLock { lines.append(line) } }
        var all: [String] { lock.withLock { lines } }
    }

    struct CouldNotStart: Error {}

    /// The request lines received so far, in order.
    var requestLines: [String] { seen.all }

    /// `target` is scheme, host and port. The request path is added to it.
    init(status: Int = 302, redirectingTo target: String) throws {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { throw CouldNotStart() }
        var yes: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var address = sockaddr_in()
        address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        address.sin_family = sa_family_t(AF_INET)
        address.sin_port = 0
        address.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))
        let size = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, size) }
        }
        var actual = sockaddr_in()
        var actualSize = size
        let named = withUnsafeMutablePointer(to: &actual) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(fd, $0, &actualSize) }
        }
        guard bound == 0, named == 0, listen(fd, 8) == 0 else {
            close(fd)
            throw CouldNotStart()
        }
        listener = fd
        port = Int(UInt16(bigEndian: actual.sin_port))
        let seen = seen
        let thread = Thread {
            while true {
                let client = accept(fd, nil, nil)
                if client < 0 { return } // the listener was closed
                Self.answer(client, status: status, target: target, seen: seen)
                close(client)
            }
        }
        thread.start()
    }

    deinit {
        shutdown(listener, SHUT_RDWR)
        close(listener)
    }

    private static func answer(_ client: Int32, status: Int, target: String, seen: Seen) {
        var yes: Int32 = 1
        setsockopt(client, SOL_SOCKET, SO_NOSIGPIPE, &yes, socklen_t(MemoryLayout<Int32>.size))
        var patience = timeval(tv_sec: 2, tv_usec: 0)
        setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &patience, socklen_t(MemoryLayout<timeval>.size))

        // Read the whole request, body included, before answering.
        var request = [UInt8]()
        var chunk = [UInt8](repeating: 0, count: 4_096)
        var wanted: Int?
        while wanted.map({ request.count < $0 }) ?? true {
            let count = read(client, &chunk, chunk.count)
            if count <= 0 { break }
            request.append(contentsOf: chunk[0..<count])
            if wanted == nil, let end = headEnd(request) {
                wanted = end + contentLength(String(decoding: request[0..<end], as: UTF8.self))
            }
        }
        let text = String(decoding: request, as: UTF8.self)
        let requestLine = text.components(separatedBy: "\r\n").first ?? ""
        seen.append(requestLine)
        let parts = requestLine.split(separator: " ")
        let path = parts.count >= 2 ? String(parts[1]) : "/"

        let reply = Array("HTTP/1.1 \(status) Redirect\r\nLocation: \(target)\(path)\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".utf8)
        var sent = 0
        while sent < reply.count {
            let count = reply[sent...].withUnsafeBytes { write(client, $0.baseAddress, $0.count) }
            if count <= 0 { break }
            sent += count
        }
    }

    /// The index just past the blank line that ends the request head.
    private static func headEnd(_ bytes: [UInt8]) -> Int? {
        guard bytes.count >= 4 else { return nil }
        for index in 0...(bytes.count - 4) where bytes[index] == 13 && bytes[index + 1] == 10 && bytes[index + 2] == 13 && bytes[index + 3] == 10 {
            return index + 4
        }
        return nil
    }

    private static func contentLength(_ head: String) -> Int {
        for line in head.components(separatedBy: "\r\n") {
            let pair = line.split(separator: ":", maxSplits: 1)
            if pair.count == 2, pair[0].lowercased() == "content-length" {
                return Int(pair[1].trimmingCharacters(in: .whitespaces)) ?? 0
            }
        }
        return 0
    }
}

@Suite("A redirect from the car address is refused, never followed")
struct RedirectTests {
    /// A host the address rule refuses. The .example names never resolve
    /// (RFC 2606), so a followed redirect fails this test without reaching
    /// any real host.
    private static let publicTarget = "http://public-host.example:8080"

    @Test func theTargetIsAnAddressTheRuleRefuses() {
        #expect(PairingParser.check(Self.publicTarget) == .failure(.notPrivate(address: "public-host.example:8080")))
    }

    @Test func healthAndSettingsShowTheRedirectStatusAsTheAnswer() async throws {
        let server = try LocalRedirectServer(redirectingTo: Self.publicTarget)
        let pairing = try #require(PairingParser.parse("127.0.0.1:\(server.port)", typedCode: "a-B"))
        let requests = BridgeRequests(pairing: pairing)
        // The pairing screen shows this under "No answer", Settings under "No clear answer".
        #expect(await requests.health() == .failure(.problem(.unexpectedStatus(302))))
        #expect(await requests.requestSide(.left) == .unexpectedStatus(302))
        // One request each: the server was asked, and nothing was retried.
        #expect(server.requestLines == ["GET /health HTTP/1.1", "POST /settings HTTP/1.1"])
    }

    @Test func theStreamShowsTheRedirectAsALinkError() async throws {
        let server = try LocalRedirectServer(redirectingTo: Self.publicTarget)
        let pairing = try #require(PairingParser.parse("127.0.0.1:\(server.port)", typedCode: "a-B"))
        let log = InputLog()
        let heard = await StateStreamClient(stateURL: pairing.stateURL).connectOnce { await log.append($0); return true }
        let inputs = await log.inputs
        #expect(!heard)
        #expect(inputs == [.httpStatus(302)])
        #expect(server.requestLines == ["GET /state HTTP/1.1"])
        var monitor = LinkMonitor()
        monitor.start(atMs: 0)
        for input in inputs { monitor.handle(input, atMs: 10) }
        #expect(monitor.display(atMs: 10) == .error(.httpStatus(302)))
    }

    @Test func theRefusalDoesNotDependOnTheSession() async throws {
        // A plain session with no delegate of its own: the refusal travels with each request.
        let plain = URLSession(configuration: .ephemeral)
        let server = try LocalRedirectServer(redirectingTo: Self.publicTarget)
        let pairing = try #require(PairingParser.parse("127.0.0.1:\(server.port)", typedCode: "a-B"))
        let requests = BridgeRequests(pairing: pairing, session: plain)
        #expect(await requests.health() == .failure(.problem(.unexpectedStatus(302))))
        #expect(await requests.requestSide(.right) == .unexpectedStatus(302))
        let log = InputLog()
        _ = await StateStreamClient(stateURL: pairing.stateURL, session: plain).connectOnce { await log.append($0); return true }
        #expect(await log.inputs == [.httpStatus(302)])
        #expect(server.requestLines.count == 3)
    }

    @Test(arguments: [301, 302, 303, 307, 308])
    func everyRedirectStatusIsRefused(status: Int) async throws {
        let server = try LocalRedirectServer(status: status, redirectingTo: Self.publicTarget)
        let pairing = try #require(PairingParser.parse("127.0.0.1:\(server.port)", typedCode: "a-B"))
        let requests = BridgeRequests(pairing: pairing)
        #expect(await requests.health() == .failure(.problem(.unexpectedStatus(status))))
        #expect(await requests.requestSide(.left) == .unexpectedStatus(status))
        let log = InputLog()
        _ = await StateStreamClient(stateURL: pairing.stateURL).connectOnce { await log.append($0); return true }
        #expect(await log.inputs == [.httpStatus(status)])
        #expect(server.requestLines == ["GET /health HTTP/1.1", "POST /settings HTTP/1.1", "GET /state HTTP/1.1"])
    }
}
#endif
