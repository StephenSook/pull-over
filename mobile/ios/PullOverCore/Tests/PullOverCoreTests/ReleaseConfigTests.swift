import Foundation
import Testing
@testable import PullOverCore

/// App Store declarations, read from the source tree. Apple checks the
/// privacy manifest at upload (ITMS-91053) and the Info.plist strings at
/// review, so a drift here is a rejection, not a style problem.
@Suite("Release declarations")
struct ReleaseConfigTests {
    private func plist(_ path: String) throws -> [String: Any] {
        let data = try Data(contentsOf: Fixture.iosRoot.appending(path: path))
        let object = try PropertyListSerialization.propertyList(from: data, format: nil)
        return try #require(object as? [String: Any])
    }

    /// Swift sources compiled into the app or its extension.
    private func shippedSources() throws -> [(path: String, text: String)] {
        var out: [(String, String)] = []
        for folder in ["PullOver", "Shared", "PullOverLiveActivity", "PullOverCore/Sources"] {
            let root = Fixture.iosRoot.appending(path: folder)
            let walker = try #require(FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil))
            for case let url as URL in walker where url.pathExtension == "swift" {
                out.append((url.path(percentEncoded: false), try String(contentsOf: url, encoding: .utf8)))
            }
        }
        return out
    }

    /// Required-reason API symbols and the manifest category each needs.
    private static let requiredReasonSymbols: [(symbol: String, category: String)] = [
        ("UserDefaults", "NSPrivacyAccessedAPICategoryUserDefaults"),
        ("NSUserDefaults", "NSPrivacyAccessedAPICategoryUserDefaults"),
        ("systemUptime", "NSPrivacyAccessedAPICategorySystemBootTime"),
        ("mach_absolute_time", "NSPrivacyAccessedAPICategorySystemBootTime"),
        ("creationDate", "NSPrivacyAccessedAPICategoryFileTimestamp"),
        ("modificationDate", "NSPrivacyAccessedAPICategoryFileTimestamp"),
        ("contentModificationDate", "NSPrivacyAccessedAPICategoryFileTimestamp"),
        ("attributesOfItem", "NSPrivacyAccessedAPICategoryFileTimestamp"),
        ("volumeAvailableCapacity", "NSPrivacyAccessedAPICategoryDiskSpace"),
        ("systemFreeSize", "NSPrivacyAccessedAPICategoryDiskSpace"),
        ("activeInputModes", "NSPrivacyAccessedAPICategoryActiveKeyboards"),
    ]

    @Test func theAppHasAPrivacyManifestThatCollectsAndTracksNothing() throws {
        let manifest = try plist("PullOver/PrivacyInfo.xcprivacy")
        #expect(manifest["NSPrivacyTracking"] as? Bool == false)
        #expect((manifest["NSPrivacyTrackingDomains"] as? [String])?.isEmpty == true)
        #expect((manifest["NSPrivacyCollectedDataTypes"] as? [Any])?.isEmpty == true)
    }

    @Test func everyRequiredReasonAPIInTheAppIsDeclared() throws {
        let manifest = try plist("PullOver/PrivacyInfo.xcprivacy")
        let entries = try #require(manifest["NSPrivacyAccessedAPITypes"] as? [[String: Any]])
        var declared: [String: [String]] = [:]
        for entry in entries {
            let category = try #require(entry["NSPrivacyAccessedAPIType"] as? String)
            declared[category] = entry["NSPrivacyAccessedAPITypeReasons"] as? [String] ?? []
        }
        var used: Set<String> = []
        for (path, text) in try shippedSources() {
            for (symbol, category) in Self.requiredReasonSymbols where text.contains(symbol) {
                used.insert(category)
                #expect(declared[category]?.isEmpty == false, "\(path) uses \(symbol) but \(category) is not declared")
            }
        }
        // The pairing address is kept in UserDefaults, read only by this app.
        #expect(used.contains("NSPrivacyAccessedAPICategoryUserDefaults"))
        #expect(declared["NSPrivacyAccessedAPICategoryUserDefaults"] == ["CA92.1"])
        // Nothing is declared that the code does not use.
        #expect(Set(declared.keys) == used)
    }

    /// The app is iPhone only. XcodeGen gives each iOS target "1,2" (iPhone
    /// and iPad) unless the target says otherwise, and an iPad build needs
    /// iPad screenshots and an iPad review.
    @Test func everyTargetIsIPhoneOnly() throws {
        let project = try String(contentsOf: Fixture.iosRoot.appending(path: "PullOver.xcodeproj/project.pbxproj"), encoding: .utf8)
        let families = project.split(separator: "\n").filter { $0.contains("TARGETED_DEVICE_FAMILY") }
        #expect(families.count >= 4)
        for line in families {
            #expect(line.trimmingCharacters(in: .whitespaces) == "TARGETED_DEVICE_FAMILY = 1;", "\(line)")
        }
    }

    @Test func theInfoPlistAnswersExportAndPermissionQuestions() throws {
        let info = try plist("PullOver/Info.plist")
        // Only the encryption built into iOS: the app speaks plain HTTP on the
        // local network and keeps the pairing code in the Keychain.
        #expect(info["ITSAppUsesNonExemptEncryption"] as? Bool == false)
        let camera = try #require(info["NSCameraUsageDescription"] as? String)
        #expect(camera.contains("scan the pairing code"))
        let network = try #require(info["NSLocalNetworkUsageDescription"] as? String)
        #expect(network.contains("car computer"))
        let ats = try #require(info["NSAppTransportSecurity"] as? [String: Any])
        #expect(ats["NSAllowsLocalNetworking"] as? Bool == true)
        #expect(ats["NSAllowsArbitraryLoads"] == nil)
    }
}

/// The privacy policy must open from inside the app and from App Store
/// Connect, signed out. It is a file in this public repository.
/// RELEASE.md is public. Internal process notes (who decided what, local
/// paths on one Mac, the signing team) live in a private file outside the
/// repo. The team ID is read from project.yml, so this test never repeats it.
@Suite("Public release notes")
struct PublicReleaseNotesTests {
    @Test func releaseNotesHoldNoLocalPathsDecisionNotesOrTeamID() throws {
        let release = try String(contentsOf: Fixture.iosRoot.appending(path: "RELEASE.md"), encoding: .utf8)
        let spec = try String(contentsOf: Fixture.iosRoot.appending(path: "project.yml"), encoding: .utf8)
        let teamLine = try #require(spec.split(separator: "\n").first { $0.contains("DEVELOPMENT_TEAM:") })
        let team = teamLine.split(separator: ":").last.map { $0.trimmingCharacters(in: .whitespaces) } ?? ""
        #expect(team.count == 10, "team ID not found in project.yml")
        #expect(release.count > 1_000, "RELEASE.md is missing or empty")
        for banned in ["/Users/", "~/", team] {
            #expect(!release.contains(banned), "RELEASE.md contains \(banned)")
        }
        #expect(!release.lowercased().contains("coordinator"), "RELEASE.md contains a decision note")
    }
}

@Suite("Privacy policy")
struct PrivacyPolicyTests {
    private static let repoPrefix = "https://github.com/StephenSook/pull-over/blob/main/"

    @Test func theLinkPointsAtAFileInThisRepository() throws {
        let link = AppLinks.privacyPolicy.absoluteString
        #expect(link.hasPrefix(Self.repoPrefix))
        let relative = String(link.dropFirst(Self.repoPrefix.count))
        let repoRoot = Fixture.iosRoot.deletingLastPathComponent().deletingLastPathComponent()
        let text = try String(contentsOf: repoRoot.appending(path: relative), encoding: .utf8)
        // The policy covers what is kept, what is sent, permissions, deletion and contact.
        for heading in ["What the app stores on your phone", "What the app sends", "Permissions", "Deleting your data", "Contact"] {
            #expect(text.contains("## \(heading)"), "missing section \(heading)")
        }
        #expect(text.contains(AppLinks.support.absoluteString))
        #expect(!containsBanned(text))
    }

    @Test func theInAppSummaryIsPlainAndMatchesThePolicy() {
        #expect(AppLinks.support.absoluteString == "https://github.com/StephenSook/pull-over/issues")
        #expect(AppLinks.privacySummary.contains("collects no data"))
        #expect(!containsBanned(AppLinks.privacySummary))
    }
}
