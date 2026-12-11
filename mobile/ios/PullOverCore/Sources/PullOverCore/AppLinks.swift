import Foundation

/// Public pages the app links to. Both open signed out, from the app and from
/// the App Store listing.
public enum AppLinks {
    /// mobile/ios/PRIVACY.md in the public repository.
    public static let privacyPolicy = URL(string: "https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md")!
    /// Questions and problem reports.
    public static let support = URL(string: "https://github.com/StephenSook/pull-over/issues")!
    /// The policy in two sentences, shown in Settings.
    public static let privacySummary = "Pull Over collects no data. The car address, the pairing code and the drive log are kept on this phone and never sent to us. The app talks only to the car computer address you give it, on your local network."
}
