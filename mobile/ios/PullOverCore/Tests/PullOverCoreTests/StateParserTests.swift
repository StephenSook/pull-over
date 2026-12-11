import Foundation
import Testing
@testable import PullOverCore

@Suite("State object parsing")
struct StateParserTests {
    @Test func parsesTheProtocolExample() throws {
        let text = """
        {"v":1,"seq":1042,"boot_id":"b7f3c2a1","state":"SIREN","since_ms":1830,"age_ms":64,"pattern":"wail",\
        "trend":"closer","ref":"OK","ai":"ON","side":"right","source":"LIVE",\
        "procs":{"mic":12345,"listener":12350,"pullover":12351,"classifier":12360,"tunes":12370},\
        "qnx":"QNX qnxqemu 8.0.0 x86_64"}
        """
        let object = try StateParser.parse(text).get()
        #expect(object.seq == 1042)
        #expect(object.bootID == "b7f3c2a1")
        #expect(object.state == .siren)
        #expect(object.sinceMs == 1830)
        #expect(object.ageMs == 64)
        #expect(object.pattern == .wail)
        #expect(object.trend == .closer)
        #expect(object.ref == .ok)
        #expect(object.ai == .on)
        #expect(object.side == .right)
        #expect(object.source == .live)
        #expect(object.procs?["pullover"] == 12351)
        #expect(object.qnx == "QNX qnxqemu 8.0.0 x86_64")
    }

    @Test(arguments: WarningState.allCases)
    func parsesEveryState(state: WarningState) throws {
        let object = try StateParser.parse(Fixture.json(seq: 1, state: state.rawValue)).get()
        #expect(object.state == state)
    }

    @Test func procsAndQnxAreOptionalButOtherFieldsAreNot() throws {
        let minimal = """
        {"v":1,"seq":1,"boot_id":"x","state":"LISTENING","since_ms":0,"age_ms":64,"pattern":"none",\
        "trend":"unknown","ref":"OK","ai":"ON","side":"left","source":"MIXED"}
        """
        let object = try StateParser.parse(minimal).get()
        #expect(object.procs == nil)
        #expect(object.qnx == nil)
        #expect(object.source == .mixed)

        let missingAge = minimal.replacingOccurrences(of: "\"age_ms\":64,", with: "")
        #expect(StateParser.parse(missingAge) == .failure(.malformed("missing age_ms")))
    }

    @Test func unknownExtraFieldsAreIgnored() throws {
        let text = Fixture.json(seq: 5).replacingOccurrences(of: "\"v\":1,", with: "\"v\":1,\"note\":\"extra\",")
        #expect(try StateParser.parse(text).get().seq == 5)
    }

    @Test(arguments: [
        "", "not json", "{", "[]", "[1,2]", "42", "\"SIREN\"", "null", "{\"v\":1,\"seq\":}",
    ])
    func malformedJSONIsRefused(text: String) {
        #expect(StateParser.parse(text) == .failure(.malformed("not a JSON object")))
    }

    @Test func nonObjectsAreMalformedNotVersionErrors() {
        #expect(StateParser.parse("[]") == .failure(.malformed("not a JSON object")))
        #expect(StateParser.parse("not json") == .failure(.malformed("not a JSON object")))
    }

    @Test func otherVersionsAreRefused() {
        #expect(StateParser.parse(Fixture.json(v: "2", seq: 1)) == .failure(.unsupportedVersion(2)))
        #expect(StateParser.parse(Fixture.json(v: "0", seq: 1)) == .failure(.unsupportedVersion(0)))
        #expect(StateParser.parse(Fixture.json(v: "\"1\"", seq: 1)) == .failure(.unsupportedVersion(nil)))
        #expect(StateParser.parse(Fixture.json(v: "true", seq: 1)) == .failure(.unsupportedVersion(nil)))
        #expect(StateParser.parse(Fixture.json(v: "null", seq: 1)) == .failure(.unsupportedVersion(nil)))
        let noVersion = Fixture.json(seq: 1).replacingOccurrences(of: "\"v\":1,", with: "")
        #expect(StateParser.parse(noVersion) == .failure(.unsupportedVersion(nil)))
    }

    @Test func valuesOutsideTheProtocolAreMalformed() {
        let cases = [
            Fixture.json(seq: 1, state: "PANIC"),
            Fixture.json(seq: 1, pattern: "whoop"),
            Fixture.json(seq: 1, trend: "towards"),
            Fixture.json(seq: 1, ref: "ok"),
            Fixture.json(seq: 1, ai: "MAYBE"),
            Fixture.json(seq: 1, side: "middle"),
            Fixture.json(seq: 1, source: "FAKE"),
            Fixture.json(seq: -1),
            Fixture.json(seq: 1, sinceMs: -5),
            Fixture.json(seq: 1, ageMs: -1),
            Fixture.json(seq: 1, boot: ""),
            Fixture.json(seq: 1).replacingOccurrences(of: "\"seq\":1", with: "\"seq\":\"1\""),
        ]
        for text in cases {
            guard case .failure(.malformed) = StateParser.parse(text) else {
                Issue.record("not refused as malformed: \(text)")
                continue
            }
        }
    }
}
