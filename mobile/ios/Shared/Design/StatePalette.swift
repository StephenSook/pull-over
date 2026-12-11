import SwiftUI

/// State colours for the warning screen (web/DESIGN.md section 1.2; working
/// copy web/shared/dash-view.css). Night is the default in a car and follows
/// dark mode; day follows light mode. Colour is never the only cue: every
/// state also has its own word and its own shape.
struct StatePalette: Equatable {
    var ground: Color
    var text: Color
    /// The shape and the frame.
    var accent: Color
    var muted: Color
    var chipGround: Color
    var chipText: Color
    /// A solid frame in the accent colour (caution and fault).
    var hasFrame: Bool
    /// Diagonal stripes over the ground (fault only).
    var stripe: Color?

    /// `tone` is a Tone raw value: calm, alert, caution, fault or link.
    static func of(tone: String, night: Bool) -> StatePalette {
        if tone == "alert" {
            // The alert is the same in both themes. SIREN always looks the same.
            return StatePalette(
                ground: alertRed, text: .white, accent: .white, muted: Color(hex: 0xFFE3E6),
                chipGround: night ? Color(hex: 0xF6F2E4) : .white,
                chipText: night ? Color(hex: 0x070B14) : Color(hex: 0x0A1020),
                hasFrame: false, stripe: nil
            )
        }
        if tone == "link" {
            return night
                ? StatePalette(
                    ground: Color(hex: 0x3B4049), text: Color(hex: 0xEEF0F3), accent: Color(hex: 0xEEF0F3), muted: Color(hex: 0xD3D7DE),
                    chipGround: Color(hex: 0xF6F2E4), chipText: Color(hex: 0x070B14), hasFrame: false, stripe: nil
                )
                : StatePalette(
                    ground: Color(hex: 0xC3C7CF), text: Color(hex: 0x10141C), accent: Color(hex: 0x10141C), muted: Color(hex: 0x262C38),
                    chipGround: Color(hex: 0x0A1020), chipText: Color(hex: 0xF6F2E4), hasFrame: false, stripe: nil
                )
        }
        let accent: Color
        var stripe: Color?
        switch tone {
        case "caution":
            accent = Color(hex: night ? 0xFFC533 : 0x8A5200)
        case "fault":
            accent = Color(hex: night ? 0xFF9DB0 : 0x8F1238)
            stripe = night ? Color.white.opacity(0.06) : Color(hex: 0x0A1020).opacity(0.07)
        default:
            accent = Color(hex: night ? 0x45E0A0 : 0x0A6B47)
        }
        return StatePalette(
            ground: Color(hex: night ? 0x070B14 : 0xF6F2E4),
            text: Color(hex: night ? 0xF6F2E4 : 0x0A1020),
            accent: accent,
            muted: Color(hex: night ? 0xB4BCCB : 0x3D4558),
            chipGround: Color(hex: night ? 0xF6F2E4 : 0x0A1020),
            chipText: Color(hex: night ? 0x070B14 : 0xF6F2E4),
            hasFrame: tone == "caution" || tone == "fault",
            stripe: stripe
        )
    }

    /// The alert ground. Not the brand Red, which is too light for white text.
    static let alertRed = Color(hex: 0xA80018)
}

/// The fault ground: 45 degree bands, `band` on and `band` off.
struct FaultStripes: View {
    let color: Color
    let band: CGFloat

    var body: some View {
        Canvas { context, size in
            guard band > 0 else { return }
            var path = Path()
            var x = -size.height - 2 * band
            while x < size.width {
                path.move(to: CGPoint(x: x, y: size.height))
                path.addLine(to: CGPoint(x: x + size.height, y: 0))
                path.addLine(to: CGPoint(x: x + size.height + band, y: 0))
                path.addLine(to: CGPoint(x: x + band, y: size.height))
                path.closeSubpath()
                x += 2 * band
            }
            context.fill(path, with: .color(color))
        }
        .accessibilityHidden(true)
    }
}
