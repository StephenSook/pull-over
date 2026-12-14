import SwiftUI

// The Live Activity drawings: the lock screen card and the Dynamic Island
// parts. They live in Shared so the extension draws them and the app can show
// the same views in its debug gallery.

/// What to draw, with the stale rule applied: when the app has stopped
/// updating, the activity says so instead of showing an old state as current.
struct ActivityShown: Equatable {
    var word: String
    var action: String?
    var line: String
    var shape: String
    var tone: String
    var chips: [String]
    var age: String?
    var reminder: String?
    var isStale: Bool

    static let staleWord = "NOT UPDATING"
    static let staleLine = "Open Pull Over."
    static let staleReminder = "Watch the dash"
    static let placeholderChip = "PLACEHOLDER, not a QNX run"

    init(state: PullOverActivityAttributes.ContentState, isStale: Bool) {
        var chips: [String] = []
        if let label = state.sourceLabel { chips.append(label) }
        if state.isPlaceholder { chips.append(Self.placeholderChip) }
        self.chips = chips
        self.isStale = isStale
        if isStale {
            word = Self.staleWord
            action = nil
            line = Self.staleLine
            shape = "unlink"
            tone = "link"
            age = nil
            reminder = Self.staleReminder
        } else {
            word = state.word
            action = state.action
            line = state.line
            shape = state.shape
            tone = state.tone
            age = state.ageText
            reminder = state.reminder
        }
    }

    var isAlert: Bool { tone == "alert" }

    var spoken: String {
        var parts = [word]
        if let action { parts.append(action) }
        parts.append(line)
        if let reminder { parts.append(reminder) }
        // The extension has no PullOverCore. Match Presenter.spokenChips for live state with no input.
        if chips == ["No input"] {
            parts.append("No input")
        } else if !chips.isEmpty {
            parts.append(chips.joined(separator: ", ") + ", not live data")
        }
        return parts.map { $0.hasSuffix(".") ? String($0.dropLast()) : $0 }.joined(separator: ". ") + "."
    }
}

extension StatePalette {
    /// The tone ground as one colour that follows light and dark mode, for
    /// places that take a colour and not a view (the activity background).
    static func dynamicGround(tone: String) -> Color {
        Color(uiColor: UIColor { traits in
            UIColor(StatePalette.of(tone: tone, night: traits.userInterfaceStyle == .dark).ground)
        })
    }
}

/// The lock screen card: tone ground, shape, word, action, line and chips.
struct ActivityLockScreenView: View {
    let shown: ActivityShown
    let driveName: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = StatePalette.of(tone: shown.tone, night: scheme == .dark)
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .center, spacing: 14) {
                StateShapeView(name: shown.shape, color: palette.accent)
                    .frame(width: 58, height: 58)
                VStack(alignment: .leading, spacing: 0) {
                    Text(shown.word)
                        .font(.poDisplay(fixed: shown.action == nil ? 34 : 24))
                        .lineLimit(1)
                        .minimumScaleFactor(0.6)
                    if let action = shown.action {
                        Text(action)
                            .font(.poDisplay(fixed: 38))
                            .lineLimit(1)
                            .minimumScaleFactor(0.6)
                            .padding(.top, -6)
                    }
                    Text(shown.line)
                        .font(.poBody(.semibold, fixed: shown.reminder == nil ? 15 : 13.5))
                        .lineLimit(3)
                        .minimumScaleFactor(0.8)
                        .fixedSize(horizontal: false, vertical: true)
                    if let reminder = shown.reminder {
                        // Its own line, so it is never cut off.
                        Text(reminder.uppercased())
                            .font(.poDisplay(fixed: 19))
                            .lineLimit(1)
                            .fixedSize()
                            .padding(.top, 1)
                    }
                }
                .foregroundStyle(palette.text)
                Spacer(minLength: 0)
            }
            let small = Text([driveName, shown.age].compactMap { $0 }.joined(separator: ", "))
                .font(.poBody(.semibold, fixed: 12))
                .monospacedDigit()
                .foregroundStyle(palette.muted)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            let chips = ForEach(shown.chips, id: \.self) { chip in
                // The whole label always shows: a source label is never cut.
                LabelChip(text: chip, ground: palette.chipGround, ink: palette.chipText, fixedSize: 10)
                    .fixedSize()
            }
            if shown.chips.count > 1 {
                HStack(alignment: .center, spacing: 6) { chips }
                small.frame(maxWidth: .infinity, alignment: .trailing).padding(.top, -4)
            } else {
                HStack(alignment: .center, spacing: 6) {
                    chips
                    Spacer(minLength: 4)
                    small
                }
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            ZStack {
                palette.ground
                if let stripe = palette.stripe {
                    FaultStripes(color: stripe, band: 14)
                }
            }
        }
        .overlay {
            if palette.hasFrame {
                ContainerRelativeShape().strokeBorder(palette.accent, lineWidth: 4)
            } else if shown.isAlert {
                // Solid here: the lock screen does not run a stepped frame.
                ContainerRelativeShape().strokeBorder(Color.white, lineWidth: 5)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(shown.spoken)
    }
}

/// The Dynamic Island is always black, so it uses the night colours. During a
/// siren the arrow sits on a tile in the alert red.
struct ActivityIslandShape: View {
    let shown: ActivityShown
    var size: CGFloat = 44

    var body: some View {
        let palette = StatePalette.of(tone: shown.tone, night: true)
        StateShapeView(name: shown.shape, color: palette.accent)
            .padding(shown.isAlert ? size * 0.16 : 0)
            .frame(width: size, height: size)
            .background {
                if shown.isAlert {
                    RoundedRectangle(cornerRadius: size * Radius.markFraction).fill(StatePalette.alertRed)
                }
            }
            .accessibilityHidden(true)
    }
}

struct ActivityIslandCenter: View {
    let shown: ActivityShown

    var body: some View {
        let palette = StatePalette.of(tone: shown.tone, night: true)
        VStack(spacing: -4) {
            Text(shown.word)
                .font(.poDisplay(fixed: shown.action == nil ? 26 : 18))
                .foregroundStyle(shown.isAlert ? Color.white : palette.accent)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
            if let action = shown.action {
                Text(action)
                    .font(.poDisplay(fixed: 28))
                    .foregroundStyle(.white)
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(shown.spoken)
    }
}

struct ActivityIslandTrailing: View {
    let shown: ActivityShown

    var body: some View {
        if let chip = shown.chips.first {
            LabelChip(text: chip, ground: Color(hex: 0xF6F2E4), ink: Color(hex: 0x070B14), fixedSize: 10)
                .lineLimit(1)
                .accessibilityHidden(true)
        }
    }
}

struct ActivityIslandBottom: View {
    let shown: ActivityShown

    var body: some View {
        let palette = StatePalette.of(tone: "link", night: true)
        VStack(spacing: 3) {
            Text(shown.reminder.map { "\(shown.line) \($0)." } ?? shown.line)
                .font(.poBody(.semibold, fixed: 14))
                .foregroundStyle(.white)
                .multilineTextAlignment(.center)
                .lineLimit(2)
                .minimumScaleFactor(0.8)
            let small = (shown.chips.dropFirst() + [shown.age].compactMap { $0 }).joined(separator: ", ")
            if !small.isEmpty {
                Text(small)
                    .font(.poBody(.semibold, fixed: 11))
                    .monospacedDigit()
                    .foregroundStyle(palette.muted)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
        }
        .accessibilityHidden(true)
    }
}

/// Compact trailing: the state word, with the source label above it when the
/// data is not live.
struct ActivityIslandCompactWord: View {
    let shown: ActivityShown

    var body: some View {
        let palette = StatePalette.of(tone: shown.tone, night: true)
        VStack(alignment: .trailing, spacing: -2) {
            if let chip = shown.chips.first {
                Text(chip.uppercased())
                    .font(.poBody(.extrabold, fixed: 8))
                    .foregroundStyle(Color(hex: 0xF6F2E4))
            }
            Text(shown.word)
                .font(.poDisplay(fixed: 15))
                .foregroundStyle(shown.isAlert ? Color.white : palette.accent)
        }
        .lineLimit(1)
        .minimumScaleFactor(0.6)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(shown.spoken)
    }
}
