import SwiftUI
import UIKit

// The shared design reference (web/DESIGN.md) as named values. The web code
// is the working copy; these are the app values from its tables.
//
// Two colour systems, on purpose:
//   Brand colours  screens that are not the warning screen (idle, pairing,
//                  drive log, settings).
//   State colours  the warning screen only (StatePalette.swift). Brand
//                  colours never appear inside it.

extension Color {
    /// 0xRRGGBB in sRGB.
    init(hex: UInt32) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: 1
        )
    }
}

/// Brand colours (DESIGN.md 1.1). Text is Ink on light grounds and Paper on
/// dark grounds, nothing else. Red, Amber and Sky carry Ink text only.
enum Brand {
    static let signal = Color(hex: 0xFFD400)
    static let ink = Color(hex: 0x0A1633)
    static let inkDeep = Color(hex: 0x06102A)
    static let paper = Color(hex: 0xFBF7EA)
    static let white = Color(hex: 0xFFFFFF)
    static let red = Color(hex: 0xFF4B3E)
    static let amber = Color(hex: 0xFF9A1F)
    static let sky = Color(hex: 0x5CC8FF)
    static let blue = Color(hex: 0x2443D6)
}

/// The brand colours by role, for light and dark mode.
struct BrandTheme {
    let isDark: Bool

    init(_ scheme: ColorScheme) {
        isDark = scheme == .dark
    }

    /// The page ground.
    var ground: Color { isDark ? Brand.inkDeep : Brand.paper }
    /// The hero sheet at the top of a screen.
    var sheet: Color { isDark ? Brand.ink : Brand.signal }
    /// Text on the ground, the sheet and on cards.
    var text: Color { isDark ? Brand.paper : Brand.ink }
    /// Card ground.
    var card: Color { isDark ? Brand.ink : Brand.white }
    /// Borders: Ink on light grounds, Paper on dark grounds.
    var border: Color { isDark ? Brand.paper : Brand.ink }
    /// Hard shadows: Ink deep at 34%, black at 45% on dark grounds.
    var shadow: Color { isDark ? Color.black.opacity(0.45) : Brand.inkDeep.opacity(0.34) }
    /// Focus ring and control tint: Blue on Paper and White, Signal on dark.
    var focus: Color { isDark ? Brand.signal : Brand.blue }
    /// The accent word colour on dark grounds.
    var accent: Color { isDark ? Brand.signal : Brand.ink }
}

/// Spacing steps in points: 4, 8, 12, 16, 24, 32, 48, 64, 96.
enum Space {
    static let s4: CGFloat = 4
    static let s8: CGFloat = 8
    static let s12: CGFloat = 12
    static let s16: CGFloat = 16
    static let s24: CGFloat = 24
    static let s32: CGFloat = 32
    static let s48: CGFloat = 48
    static let s64: CGFloat = 64
    static let s96: CGFloat = 96

    /// Page side padding on a phone.
    static let page: CGFloat = 20
    /// Gap between cards.
    static let cardGap: CGFloat = 16
    /// Card inner padding.
    static let cardPad: CGFloat = 20
    /// Smallest tap target.
    static let tap: CGFloat = 48
    /// Tap target for anything used while the car moves.
    static let tapDriving: CGFloat = 64
}

enum Radius {
    static let chip: CGFloat = 8
    static let button: CGFloat = 14
    static let card: CGFloat = 16
    /// Sticker and app icon mark: 24% of the side.
    static let markFraction: CGFloat = 0.24
    /// Depth of the bowl-curved bottom edge of a sheet.
    static let bowl: CGFloat = 40
}

enum Stroke {
    /// Solid border.
    static let solid: CGFloat = 3
    /// Dashed border for "not here yet" and placeholder marks.
    static let dashed: CGFloat = 2.5
    static let dashPattern: [CGFloat] = [7, 5]
}

/// Hard shadows with no blur, like a sticker lifted off paper.
enum HardShadow {
    static let rest = CGSize(width: 6.4, height: 8.8)
    static let pressed = CGSize(width: 1.6, height: 2.2)
    /// How far the element itself moves when pressed.
    static let pressedMove = CGSize(width: 3.2, height: 4.5)
}

/// Motion tokens (DESIGN.md section 4). Motion lives on screens that are not
/// the warning screen. With Reduce Motion on, none of these run.
enum Motion {
    static let pressSeconds = 0.16
    static let entranceSeconds = 0.8
    static let entranceStagger = 0.08
    static let entranceOffset: CGFloat = 48
    static let curtainLayerSeconds = 1.05
    static let curtainStagger = 0.09

    /// Quart out: things arriving.
    static func easeOut(_ seconds: Double) -> Animation {
        .timingCurve(0.165, 0.84, 0.44, 1, duration: seconds)
    }

    /// Quart in-out: curtain layers.
    static func easeInOut(_ seconds: Double) -> Animation {
        .timingCurve(0.77, 0, 0.175, 1, duration: seconds)
    }

    /// Back out with a small overshoot: stickers and badges.
    static let pop = Animation.spring(response: 0.5, dampingFraction: 0.58)

    static let press = Animation.easeInOut(duration: pressSeconds)
}

/// The two bundled families (both SIL OFL 1.1, see Shared/Fonts).
enum Typeface {
    /// Barlow Condensed 800: display, always upper case.
    static let display = "BarlowCondensed-ExtraBold"

    /// Inter Tight at the four weights the design uses. These are the named
    /// instances of the bundled variable font.
    enum Body: String {
        case regular = "InterTight-Regular"
        case semibold = "InterTight-Regular_SemiBold"
        case bold = "InterTight-Regular_Bold"
        case extrabold = "InterTight-Regular_ExtraBold"
    }

    static let all = [display, Body.regular.rawValue, Body.semibold.rawValue, Body.bold.rawValue, Body.extrabold.rawValue]

    /// Names from `all` that iOS could not load. Empty when the fonts are bundled right.
    static func missing() -> [String] {
        all.filter { UIFont(name: $0, size: 12) == nil }
    }
}

/// The app type scale (DESIGN.md section 2), in points. Every style grows
/// with Dynamic Type.
extension Font {
    static let poDisplayL = Font.custom(Typeface.display, size: 56, relativeTo: .largeTitle)
    static let poDisplayM = Font.custom(Typeface.display, size: 40, relativeTo: .title)
    static let poDisplayS = Font.custom(Typeface.display, size: 28, relativeTo: .title2)
    static let poCardHeading = Font.custom(Typeface.display, size: 24, relativeTo: .title3)
    static let poButton = Font.custom(Typeface.display, size: 22, relativeTo: .title3)
    static let poLede = Font.custom(Typeface.Body.semibold.rawValue, size: 20, relativeTo: .title3)
    static let poBody = Font.custom(Typeface.Body.regular.rawValue, size: 17, relativeTo: .body)
    static let poBodyStrong = Font.custom(Typeface.Body.bold.rawValue, size: 17, relativeTo: .body)
    static let poLabel = Font.custom(Typeface.Body.extrabold.rawValue, size: 13, relativeTo: .footnote)
    static let poSmall = Font.custom(Typeface.Body.semibold.rawValue, size: 15, relativeTo: .subheadline)

    /// Display type at a size taken from the screen (the warning screen).
    static func poDisplay(fixed size: CGFloat) -> Font {
        .custom(Typeface.display, fixedSize: size)
    }

    /// Body type at a size taken from the screen (the warning screen).
    static func poBody(_ weight: Typeface.Body, fixed size: CGFloat) -> Font {
        .custom(weight.rawValue, fixedSize: size)
    }
}

extension View {
    /// Label and chip text: upper case with +4% tracking.
    func poLabelStyle() -> some View {
        font(.poLabel).textCase(.uppercase).kerning(0.5)
    }
}
