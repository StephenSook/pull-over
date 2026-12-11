import SwiftUI
import UIKit

/// Colours for each tone. Colour is never the only cue: every state also has
/// its own symbol and its own words. Each colour keeps at least 4.5:1 contrast
/// against the system background in light and dark mode.
enum ToneStyle {
    static func color(_ tone: String) -> Color {
        switch tone {
        case "alert": adaptive(light: 0xB0_00_20, dark: 0xFF_6B_6B)
        case "calm": adaptive(light: 0x1B_6E_33, dark: 0x6F_DC_8C)
        case "caution": adaptive(light: 0x8A_4B_00, dark: 0xFF_C1_4D)
        case "fault": adaptive(light: 0x7B_1F_A2, dark: 0xD8_9B_FF)
        default: Color(uiColor: .secondaryLabel)
        }
    }

    /// The full-screen siren background: deep red with white text (about 7:1).
    static let sirenBackground = Color(red: 0.69, green: 0.0, blue: 0.13)

    /// The REPLAY label: black on yellow, readable in both modes.
    static let replayBackground = Color(red: 1.0, green: 0.84, blue: 0.0)

    private static func adaptive(light: UInt32, dark: UInt32) -> Color {
        Color(uiColor: UIColor { traits in
            traits.userInterfaceStyle == .dark ? uiColor(dark) : uiColor(light)
        })
    }

    private static func uiColor(_ hex: UInt32) -> UIColor {
        UIColor(
            red: CGFloat((hex >> 16) & 0xFF) / 255,
            green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255,
            alpha: 1
        )
    }
}
