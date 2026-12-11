import PullOverCore
import SwiftUI

/// Full screen while SIREN lasts: the warning screen with nothing else on it.
/// White on the alert red, the block arrow on the side to pull over to, the
/// word SIREN and the action as the largest text. The frame steps once a
/// second and is solid with Reduce Motion on. Nothing here needs a tap.
struct SirenAlertView: View {
    let screen: ScreenText
    let chips: [String]

    var body: some View {
        WarningBoard(screen: screen, chips: chips)
            .contentShape(Rectangle())
            .statusBarHidden()
            .accessibilityAddTraits(.isModal)
    }
}
