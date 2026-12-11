import PullOverCore
import SwiftUI

// The warning screen: the same layout, words, shapes and state colours as the
// car's dash (web/DESIGN.md sections 1.2, 8 and 9). Safety rules beat style
// here: the state word and the action are the biggest things, state is never
// colour alone (word plus shape plus tone), nothing animates except the alert
// frame, which steps once a second, and states change as cuts.

/// Sizes from the alert layout. u is 1% of the shorter side, w 1% of the
/// width, h 1% of the height of the space the board has.
struct BoardMetrics {
    let size: CGSize
    /// Dynamic Type, applied to the small text only. The word and the action
    /// are already as large as the screen allows.
    let textScale: CGFloat

    var u: CGFloat { min(size.width, size.height) / 100 }
    var w: CGFloat { size.width / 100 }
    var h: CGFloat { size.height / 100 }
    var isTall: Bool { size.height >= size.width }

    func word(alert: Bool) -> CGFloat {
        if isTall { return (alert ? 13 : 17) * w }
        return alert ? max(20, min(13 * h, 6 * w)) : max(22, min(21 * h, 9.2 * w))
    }

    var action: CGFloat { isTall ? 19 * w : max(28, min(22 * h, 10 * w)) }
    var line: CGFloat { max(12, (isTall ? 5.4 : 5.8) * u) * textScale }
    var recall: CGFloat { max(12, (isTall ? 4.8 : 5.0) * u) * textScale }
    var notice: CGFloat { max(11, (isTall ? 4.2 : 3.8) * u) * textScale }
    var small: CGFloat { max(10, (isTall ? 3.6 : 3.4) * u) * textScale }
    var shapeWidth: CGFloat { isTall ? 56 * w : 32 * w }
    var arrowWidth: CGFloat { isTall ? 56 * w : 34 * w }
    var shapeMaxHeight: CGFloat { isTall ? 34 * h : 62 * h }
}

struct WarningBoard<Controls: View>: View {
    let screen: ScreenText
    let chips: [String]
    @ViewBuilder var controls: Controls

    @Environment(\.colorScheme) private var scheme
    @ScaledMetric(relativeTo: .body) private var typeScale: CGFloat = 1

    var body: some View {
        // Night follows dark mode, day follows light mode. The alert is the same in both.
        let palette = StatePalette.of(tone: screen.tone.rawValue, night: scheme == .dark)
        GeometryReader { proxy in
            let tall = proxy.size.height >= proxy.size.width
            let metrics = BoardMetrics(size: proxy.size, textScale: min(max(typeScale, 1), tall ? 1.45 : 1.2))
            VStack(spacing: 0) {
                labelRow(metrics, palette)
                main(metrics, palette)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(screen.accessibilityLabel)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilitySortPriority(3)
                notices(metrics, palette)
                facts(metrics, palette)
                bottomBar(metrics, palette)
            }
            .foregroundStyle(palette.text)
        }
        .background {
            GeometryReader { proxy in
                ZStack {
                    palette.ground
                    if let stripe = palette.stripe {
                        FaultStripes(color: stripe, band: 4 * min(proxy.size.width, proxy.size.height) / 100)
                    }
                }
            }
            .ignoresSafeArea()
        }
        .overlay {
            GeometryReader { proxy in
                let u = min(proxy.size.width, proxy.size.height) / 100
                // Phones with a home indicator have round screen corners.
                let corner: CGFloat = proxy.safeAreaInsets.bottom > 0 || proxy.safeAreaInsets.leading > 0 ? 50 : 0
                Group {
                    if screen.isAlert {
                        AlertFrame(lineWidth: 2.2 * u, cornerRadius: corner)
                    } else if palette.hasFrame {
                        RoundedRectangle(cornerRadius: corner).strokeBorder(palette.accent, lineWidth: 1.6 * u)
                    }
                }
                .ignoresSafeArea()
            }
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
        // Cuts only: no state change on this screen is animated.
        .transaction { $0.animation = nil }
    }

    // MARK: Rows

    @ViewBuilder private func labelRow(_ m: BoardMetrics, _ palette: StatePalette) -> some View {
        if !chips.isEmpty {
            WrapLayout(spacing: 1.2 * m.u, lineSpacing: 1.2 * m.u) {
                ForEach(chips, id: \.self) { chip in
                    LabelChip(text: chip, ground: palette.chipGround, ink: palette.chipText, fixedSize: m.small)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 4 * m.u)
            .padding(.top, 3 * m.u)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(chips.joined(separator: ". ") + ". Not live data.")
            .accessibilitySortPriority(2)
        }
    }

    @ViewBuilder private func main(_ m: BoardMetrics, _ palette: StatePalette) -> some View {
        let shape = StateShapeView(name: screen.shape.rawValue, color: palette.accent)
        if m.isTall {
            VStack(spacing: 2 * m.u) {
                shape
                    .frame(maxWidth: m.shapeWidth, maxHeight: m.shapeMaxHeight)
                    .layoutPriority(-1)
                words(m, palette, alignment: .center)
            }
            .padding(.horizontal, 5 * m.w)
            .padding(.vertical, 2 * m.h)
        } else {
            // Wide: shape left of the words. For SIREN the arrow sits on the
            // side to pull over to.
            let arrowOnRight = screen.shape == .arrowRight
            HStack(spacing: 5 * m.w) {
                if !arrowOnRight {
                    shape.frame(width: screen.isAlert ? m.arrowWidth : m.shapeWidth).frame(maxHeight: m.shapeMaxHeight)
                }
                words(m, palette, alignment: .leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if arrowOnRight {
                    shape.frame(width: m.arrowWidth).frame(maxHeight: m.shapeMaxHeight)
                }
            }
            .padding(.horizontal, 6 * m.w)
            .padding(.vertical, 2 * m.h)
        }
    }

    private func words(_ m: BoardMetrics, _ palette: StatePalette, alignment: HorizontalAlignment) -> some View {
        let textAlignment: TextAlignment = alignment == .center ? .center : .leading
        return VStack(alignment: alignment, spacing: 0) {
            BoardWord(text: screen.word, size: m.word(alert: screen.isAlert), alignment: alignment)
            if let action = screen.action {
                // The one thing to do: the largest text on the screen.
                BoardWord(text: action, size: m.action, alignment: alignment)
                    .padding(.top, m.action * 0.1)
            }
            Text(screen.line)
                .font(.poBody(.semibold, fixed: m.line))
                .monospacedDigit()
                .multilineTextAlignment(textAlignment)
                .minimumScaleFactor(0.7)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, m.line * 0.6)
            if let recall = screen.recall {
                Text(recall)
                    .font(.poBody(.semibold, fixed: m.recall))
                    .monospacedDigit()
                    .foregroundStyle(palette.muted)
                    .multilineTextAlignment(textAlignment)
                    .minimumScaleFactor(0.7)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, m.recall * 0.5)
            }
            if let reminder = screen.reminder {
                // This phone can not warn now: say where to look.
                Text(reminder.uppercased())
                    .font(.poDisplay(fixed: m.isTall ? 9 * m.w : max(20, min(10 * m.h, 5 * m.w))))
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .padding(.horizontal, 3 * m.u)
                    .padding(.vertical, 1 * m.u)
                    .overlay(RoundedRectangle(cornerRadius: Radius.chip).strokeBorder(palette.text, lineWidth: Stroke.solid))
                    .padding(.top, 3 * m.u)
            }
        }
    }

    @ViewBuilder private func notices(_ m: BoardMetrics, _ palette: StatePalette) -> some View {
        if !screen.notices.isEmpty {
            VStack(alignment: .leading, spacing: 1 * m.u) {
                ForEach(screen.notices, id: \.self) { notice in
                    HStack(alignment: .center, spacing: m.notice * 0.6) {
                        Text("i")
                            .font(.poBody(.extrabold, fixed: m.notice * 0.8))
                            .frame(width: m.notice * 1.2, height: m.notice * 1.2)
                            .overlay(Circle().strokeBorder(palette.text, lineWidth: max(1.5, m.notice * 0.11)))
                        Text(notice)
                            .font(.poBody(.bold, fixed: m.notice))
                            .minimumScaleFactor(0.7)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 4 * m.u)
            .padding(.bottom, 2 * m.u)
            // The notices are part of the spoken state above.
            .accessibilityHidden(true)
        }
    }

    @ViewBuilder private func facts(_ m: BoardMetrics, _ palette: StatePalette) -> some View {
        if !screen.facts.isEmpty {
            WrapLayout(spacing: m.small * 1.6, lineSpacing: m.small * 0.4) {
                ForEach(screen.facts, id: \.self) { fact in
                    HStack(alignment: .firstTextBaseline, spacing: m.small * 0.5) {
                        Text(fact.name)
                            .font(.poBody(.semibold, fixed: m.small))
                            .foregroundStyle(palette.muted)
                        Text(fact.value)
                            .font(.poBody(.extrabold, fixed: m.small))
                            .monospacedDigit()
                    }
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 4 * m.u)
            .padding(.vertical, 2 * m.u)
            .overlay(alignment: .top) {
                Rectangle().fill(palette.text.opacity(0.35)).frame(height: max(1, 0.3 * m.u))
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(screen.facts.map { "\($0.name) \($0.value)" }.joined(separator: ", "))
            .accessibilitySortPriority(1)
        }
    }

    private func bottomBar(_ m: BoardMetrics, _ palette: StatePalette) -> some View {
        let layout = m.isTall ? AnyLayout(VStackLayout(spacing: 2 * m.u)) : AnyLayout(HStackLayout(spacing: 4 * m.u))
        return layout {
            controls
                .buttonStyle(BoardButtonStyle(palette: palette))
            Text(Presenter.prototypeLine)
                .font(.poBody(.semibold, fixed: m.small))
                .foregroundStyle(palette.muted)
                .multilineTextAlignment(m.isTall ? .center : .trailing)
                .minimumScaleFactor(0.7)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: m.isTall ? .infinity : nil)
        }
        .padding(.horizontal, 4 * m.u)
        .padding(.top, 1 * m.u)
        .padding(.bottom, 3 * m.u)
    }
}

extension WarningBoard where Controls == EmptyView {
    init(screen: ScreenText, chips: [String]) {
        self.init(screen: screen, chips: chips) { EmptyView() }
    }
}

/// A state word or an action in display type. It never clips: it tries one
/// line, then two balanced lines, then smaller.
struct BoardWord: View {
    let text: String
    let size: CGFloat
    var alignment: HorizontalAlignment = .center

    private struct Candidate: Identifiable {
        let id: Int
        let lines: [String]
        let size: CGFloat
        var scalable = false
    }

    var body: some View {
        ViewThatFits(in: .horizontal) {
            ForEach(candidates) { candidate in
                VStack(alignment: alignment, spacing: -candidate.size * 0.3) {
                    ForEach(Array(candidate.lines.enumerated()), id: \.offset) { _, line in
                        if candidate.scalable {
                            Text(line)
                                .font(.poDisplay(fixed: candidate.size))
                                .lineLimit(1)
                                .minimumScaleFactor(0.3)
                        } else {
                            Text(line)
                                .font(.poDisplay(fixed: candidate.size))
                                .lineLimit(1)
                                .fixedSize()
                        }
                    }
                }
                .kerning(candidate.size * 0.01)
                // Barlow Condensed has tall line boxes. Pull the block in so
                // the words sit close, like the dash's 0.9 line height.
                .padding(.top, -candidate.size * 0.16)
                .padding(.bottom, -candidate.size * 0.08)
            }
        }
    }

    private var candidates: [Candidate] {
        let words = text.split(separator: " ").map(String.init)
        var out = [Candidate(id: 0, lines: [text], size: size)]
        let two = Self.balanced(words)
        if two.count == 2 {
            out.append(Candidate(id: 1, lines: two, size: size))
            out.append(Candidate(id: 2, lines: two, size: size * 0.84))
        }
        if words.count >= 3 {
            out.append(Candidate(id: 3, lines: words, size: size * 0.84))
        }
        out.append(Candidate(id: 4, lines: two.isEmpty ? [text] : two, size: size * 0.84, scalable: true))
        return out
    }

    /// Two lines with the shortest longest line. On a tie the first line is
    /// the longer one, so "PULL OVER" stays together above "LEFT".
    static func balanced(_ words: [String]) -> [String] {
        guard words.count >= 2 else { return [] }
        var best: [String] = []
        var bestLength = Int.max
        for cut in 1..<words.count {
            let first = words[..<cut].joined(separator: " ")
            let second = words[cut...].joined(separator: " ")
            let longest = max(first.count, second.count)
            if longest <= bestLength {
                bestLength = longest
                best = [first, second]
            }
        }
        return best
    }
}

/// The alert frame: a white border that steps between full and 30% once a
/// second, a hard step and not a fade. One flash a second is under the limit
/// of three. Solid with Reduce Motion on.
struct AlertFrame: View {
    let lineWidth: CGFloat
    let cornerRadius: CGFloat

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var start = Date()

    private static let halfStep = Double(Presenter.alertStepMs) / 2_000

    var body: some View {
        let border = RoundedRectangle(cornerRadius: cornerRadius).strokeBorder(Color.white, lineWidth: lineWidth)
        if reduceMotion {
            border
        } else {
            TimelineView(.periodic(from: start, by: Self.halfStep)) { context in
                let steps = Int((context.date.timeIntervalSince(start) / Self.halfStep).rounded())
                border.opacity(steps.isMultiple(of: 2) ? 1 : 0.3)
            }
        }
    }
}

/// Buttons on the warning screen use the state colours: an outline in the
/// text colour, no shadow and no motion.
struct BoardButtonStyle: ButtonStyle {
    let palette: StatePalette

    func makeBody(configuration: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: Radius.button)
        configuration.label
            .font(.poButton)
            .textCase(.uppercase)
            .kerning(0.44)
            .lineLimit(1)
            .minimumScaleFactor(0.6)
            .foregroundStyle(configuration.isPressed ? palette.ground : palette.text)
            .padding(.horizontal, Space.s16)
            .frame(maxWidth: .infinity, minHeight: Space.tapDriving)
            .background(configuration.isPressed ? palette.text : Color.clear, in: shape)
            .overlay(shape.strokeBorder(palette.text, lineWidth: Stroke.solid))
            .contentShape(shape)
    }
}
