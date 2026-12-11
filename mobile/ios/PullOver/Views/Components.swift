import PullOverCore
import SwiftUI

// Brand components for screens that are not the warning screen (idle,
// pairing, drive log, settings). Values come from Shared/Design/Tokens.swift,
// which mirrors web/DESIGN.md. The warning screen has its own file and its
// own colours.

/// Display type: Barlow Condensed 800, upper case, one string per line with
/// tight leading (the design asks for 0.84 to 0.95).
struct DisplayText: View {
    let lines: [String]
    var font: Font = .poDisplayM
    var alignment: HorizontalAlignment = .leading
    @ScaledMetric(relativeTo: .title) private var tighten: CGFloat = 6

    init(_ lines: String..., font: Font = .poDisplayM, alignment: HorizontalAlignment = .leading) {
        self.lines = lines
        self.font = font
        self.alignment = alignment
    }

    var body: some View {
        VStack(alignment: alignment, spacing: -tighten) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                Text(line.uppercased())
                    .font(font)
                    .minimumScaleFactor(0.5)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(lines.joined(separator: " ").capitalizedSentence)
        .accessibilityAddTraits(.isHeader)
    }
}

extension String {
    /// "PAIR WITH A CAR" read as "Pair with a car", so VoiceOver does not spell it.
    var capitalizedSentence: String {
        guard let first else { return self }
        return String(first).uppercased() + dropFirst().lowercased()
    }
}

/// The poster button: display type, a 3 pt border and a hard shadow that the
/// button sinks into when pressed. One primary button per screen.
struct PosterButtonStyle: ButtonStyle {
    enum Kind {
        /// Ink on light grounds, Signal on dark grounds.
        case primary
        /// Paper: the second choice.
        case paper
        /// Dashed outline: a choice that takes something away.
        case dashed
    }

    var kind: Kind = .primary
    var minHeight: CGFloat = Space.tap
    @Environment(\.colorScheme) private var scheme
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        let theme = BrandTheme(scheme)
        let pressed = configuration.isPressed
        let shape = RoundedRectangle(cornerRadius: Radius.button)
        let flat = kind == .dashed || !isEnabled
        let shadow = pressed ? HardShadow.pressed : HardShadow.rest
        let move = pressed && !flat ? HardShadow.pressedMove : .zero

        configuration.label
            .font(.poButton)
            .textCase(.uppercase)
            .kerning(0.44)
            .multilineTextAlignment(.center)
            .foregroundStyle(ink(theme))
            .padding(.horizontal, Space.s24)
            .padding(.vertical, Space.s8)
            .frame(maxWidth: .infinity, minHeight: minHeight)
            .background(fill(theme), in: shape)
            .background {
                // Behind the fill: a later background sits further back.
                if !flat {
                    shape.fill(theme.shadow).offset(x: shadow.width - move.width, y: shadow.height - move.height)
                }
            }
            .overlay {
                if flat {
                    shape.strokeBorder(theme.text, style: StrokeStyle(lineWidth: Stroke.dashed, dash: Stroke.dashPattern))
                } else {
                    shape.strokeBorder(border(theme), lineWidth: Stroke.solid)
                }
            }
            .offset(x: move.width, y: move.height)
            .contentShape(shape)
            .animation(reduceMotion ? nil : Motion.press, value: pressed)
    }

    private func fill(_ theme: BrandTheme) -> Color {
        if kind == .dashed || !isEnabled { return .clear }
        switch kind {
        case .primary: return theme.isDark ? Brand.signal : Brand.ink
        case .paper, .dashed: return Brand.paper
        }
    }

    private func ink(_ theme: BrandTheme) -> Color {
        if kind == .dashed || !isEnabled { return theme.text }
        switch kind {
        case .primary: return theme.isDark ? Brand.ink : Brand.paper
        case .paper, .dashed: return Brand.ink
        }
    }

    private func border(_ theme: BrandTheme) -> Color {
        theme.isDark ? Brand.inkDeep : Brand.ink
    }
}

/// A card: flat ground, 3 pt border, hard shadow.
struct PosterCard<Content: View>: View {
    @Environment(\.colorScheme) private var scheme
    @ViewBuilder var content: Content

    var body: some View {
        let theme = BrandTheme(scheme)
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        VStack(alignment: .leading, spacing: Space.s12) {
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Space.cardPad)
        .foregroundStyle(theme.text)
        .background(theme.card, in: shape)
        .overlay(shape.strokeBorder(theme.border, lineWidth: Stroke.solid))
        .background(shape.fill(theme.shadow).offset(x: HardShadow.rest.width, y: HardShadow.rest.height))
    }
}

/// A notice: dashed outline with a heading in display type. For empty states
/// and warnings such as "No pairing password".
struct NoticeBox<Content: View>: View {
    let heading: String
    var shape: String?
    @Environment(\.colorScheme) private var scheme
    @ViewBuilder var content: Content

    var body: some View {
        let theme = BrandTheme(scheme)
        HStack(alignment: .top, spacing: Space.s12) {
            if let shape {
                StateShapeView(name: shape, color: theme.text)
                    .frame(width: 36, height: 36)
            }
            VStack(alignment: .leading, spacing: Space.s8) {
                Text(heading.uppercased())
                    .font(.poCardHeading)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityLabel(heading.capitalizedSentence)
                content
            }
        }
        .font(.poSmall)
        .foregroundStyle(theme.text)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Space.s16)
        .overlay {
            RoundedRectangle(cornerRadius: Radius.button)
                .strokeBorder(theme.text, style: StrokeStyle(lineWidth: Stroke.dashed, dash: Stroke.dashPattern))
        }
        .accessibilityElement(children: .combine)
    }
}

/// A status pill: a word plus a shape, not colour alone. On: solid with a
/// square dot. Off: dashed outline with a hollow round dot.
struct StatusPill: View {
    let text: String
    let isOn: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let theme = BrandTheme(scheme)
        let ink = isOn ? theme.ground : theme.text
        HStack(spacing: 6) {
            Group {
                if isOn {
                    RoundedRectangle(cornerRadius: 2).fill(ink)
                } else {
                    Circle().strokeBorder(ink, lineWidth: 2)
                }
            }
            .frame(width: 11, height: 11)
            .accessibilityHidden(true)
            Text(text.uppercased())
                .font(.poLabel)
                .kerning(0.6)
                .fixedSize(horizontal: false, vertical: true)
        }
        .foregroundStyle(ink)
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(isOn ? theme.text : Color.clear, in: Capsule())
        .overlay {
            if isOn {
                Capsule().strokeBorder(theme.text, lineWidth: 2)
            } else {
                Capsule().strokeBorder(theme.text, style: StrokeStyle(lineWidth: 2, dash: [5, 4]))
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
    }
}

/// A numbered step badge: a tilted Signal circle with an Ink number.
struct NumberBadge: View {
    let number: Int
    @ScaledMetric(relativeTo: .title3) private var size: CGFloat = 34

    var body: some View {
        Text(String(number))
            .font(.poCardHeading)
            .foregroundStyle(Brand.ink)
            .frame(width: size, height: size)
            .background(Brand.signal, in: Circle())
            .overlay(Circle().strokeBorder(Brand.ink, lineWidth: 2.5))
            .rotationEffect(.degrees(-6))
            .accessibilityHidden(true)
    }
}

/// A sheet edge that ends in a shallow bowl, like the sections of the site.
struct BowlEdge: Shape {
    var depth: CGFloat = Radius.bowl

    func path(in rect: CGRect) -> Path {
        var path = Path()
        let flat = rect.maxY - depth
        path.move(to: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX, y: flat))
        path.addQuadCurve(to: CGPoint(x: rect.midX, y: rect.maxY), control: CGPoint(x: rect.maxX, y: rect.maxY))
        path.addQuadCurve(to: CGPoint(x: rect.minX, y: flat), control: CGPoint(x: rect.minX, y: rect.maxY))
        path.closeSubpath()
        return path
    }
}

/// The top of a brand screen: a flat sheet (Signal in light mode, Ink in
/// dark mode) with a bowl edge, the lockup and one heading.
struct BrandHeader<Accessory: View>: View {
    let title: [String]
    var lede: String?
    var titleFont: Font = .poDisplayM
    @Environment(\.colorScheme) private var scheme
    @ScaledMetric(relativeTo: .title3) private var markSize: CGFloat = 30
    @ViewBuilder var accessory: Accessory

    var body: some View {
        let theme = BrandTheme(scheme)
        VStack(alignment: .leading, spacing: Space.s16) {
            let brand = HStack(alignment: .center, spacing: Space.s8) {
                BrandMark(ground: theme.isDark ? Brand.signal : Brand.ink, arrow: theme.isDark ? Brand.ink : Brand.signal)
                    .frame(width: markSize, height: markSize)
                Text("PULL OVER")
                    .font(.poCardHeading)
                    .kerning(0.5)
                    .lineLimit(1)
                    .fixedSize()
                    .accessibilityLabel("Pull Over")
            }
            // One row when it fits. With large text the accessory goes under
            // the name, so neither wraps.
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .center, spacing: Space.s8) {
                    brand
                    Spacer(minLength: Space.s8)
                    accessory.fixedSize()
                }
                VStack(alignment: .leading, spacing: Space.s8) {
                    brand
                    accessory
                }
            }
            DisplayText(lines: title, font: titleFont)
            if let lede {
                Text(lede)
                    .font(.poLede)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .foregroundStyle(theme.text)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, Space.page)
        .padding(.top, Space.s12)
        .padding(.bottom, Radius.bowl + Space.s12)
        .background(BowlEdge().fill(theme.sheet))
        // The same colour above the header: behind the status bar and when
        // the page is pulled down.
        .background(alignment: .top) {
            Rectangle().fill(theme.sheet).frame(height: 1_200).offset(y: -1_199)
        }
    }
}

extension BrandHeader where Accessory == EmptyView {
    init(title: [String], lede: String? = nil, titleFont: Font = .poDisplayM) {
        self.init(title: title, lede: lede, titleFont: titleFont) { EmptyView() }
    }
}

extension DisplayText {
    init(lines: [String], font: Font = .poDisplayM, alignment: HorizontalAlignment = .leading) {
        self.lines = lines
        self.font = font
        self.alignment = alignment
    }
}

/// Source chips for brand screens while a replay or a mix is on: REPLAY,
/// MIXED and the placeholder mark. Shown on every screen while they apply.
struct SourceChipRow: View {
    let chips: [String]
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        WrapLayout(spacing: Space.s8, lineSpacing: Space.s8) {
            ForEach(chips, id: \.self) { chip in
                if chip == Presenter.placeholderLabel {
                    PlaceholderChip(text: chip)
                } else {
                    BrandChip(text: chip)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(chips.joined(separator: ". ") + ". Not live data.")
    }
}

extension View {
    /// Pins the source chips above the content while any apply.
    func sourceChips(_ chips: [String]) -> some View {
        modifier(SourceChipInset(chips: chips))
    }

    /// The brand page ground behind a screen. `statusStrip` keeps the header
    /// colour behind the status bar, so scrolled content never runs under
    /// the clock.
    func brandGround(statusStrip: Bool = false) -> some View {
        modifier(BrandGround(statusStrip: statusStrip))
    }
}

private struct SourceChipInset: ViewModifier {
    let chips: [String]
    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        content.safeAreaInset(edge: .bottom, spacing: 0) {
            if !chips.isEmpty {
                SourceChipRow(chips: chips)
                    .padding(.horizontal, Space.page)
                    .padding(.vertical, Space.s8)
                    .background(BrandTheme(scheme).ground)
                    .overlay(alignment: .top) {
                        Rectangle().fill(BrandTheme(scheme).border).frame(height: Stroke.solid)
                    }
            }
        }
    }
}

private struct BrandGround: ViewModifier {
    var statusStrip = false
    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        let theme = BrandTheme(scheme)
        content
            .background(theme.ground.ignoresSafeArea())
            .overlay(alignment: .top) {
                if statusStrip {
                    Color.clear
                        .frame(maxWidth: .infinity)
                        .frame(height: 0)
                        .background(theme.sheet.ignoresSafeArea(edges: .top))
                        .accessibilityHidden(true)
                }
            }
            .tint(theme.focus)
    }
}

/// A row of a name and a value, the value in bold with tabular figures.
struct FactRow: View {
    let name: String
    let value: String

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: Space.s12) {
                Text(name).font(.poSmall)
                Spacer(minLength: Space.s8)
                Text(value).font(.poBodyStrong).monospacedDigit().multilineTextAlignment(.trailing)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(name).font(.poSmall)
                Text(value).font(.poBodyStrong).monospacedDigit()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .combine)
    }
}

/// A brand chip: a small upper case label on Paper with an Ink outline.
struct BrandChip: View {
    let text: String

    var body: some View {
        LabelChip(text: text, ground: Brand.paper, ink: Brand.ink)
            .overlay(RoundedRectangle(cornerRadius: Radius.chip).strokeBorder(Brand.ink, lineWidth: 2))
    }
}

/// A text field in the poster style: a 3 pt border and a flat ground.
struct PosterFieldStyle: TextFieldStyle {
    @Environment(\.colorScheme) private var scheme

    func _body(configuration: TextField<Self._Label>) -> some View {
        let theme = BrandTheme(scheme)
        configuration
            .font(.poBody)
            .foregroundStyle(theme.text)
            .padding(.horizontal, Space.s12)
            .frame(minHeight: Space.tap)
            .background(theme.isDark ? Brand.inkDeep : Brand.white, in: RoundedRectangle(cornerRadius: Radius.button))
            .overlay(RoundedRectangle(cornerRadius: Radius.button).strokeBorder(theme.border, lineWidth: Stroke.solid))
    }
}

/// Things arriving on a brand screen: up from 48 pt lower and from clear, with
/// 80 ms between siblings. Never used on the warning screen, and off with
/// Reduce Motion.
private struct Entrance: ViewModifier {
    let index: Int
    @State private var shown = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        let visible = shown || reduceMotion
        content
            .opacity(visible ? 1 : 0)
            .offset(y: visible ? 0 : Motion.entranceOffset)
            .onAppear {
                guard !shown else { return }
                withAnimation(Motion.easeOut(Motion.entranceSeconds).delay(Double(index) * Motion.entranceStagger)) {
                    shown = true
                }
            }
    }
}

extension View {
    func entrance(_ index: Int) -> some View {
        modifier(Entrance(index: index))
    }

    /// A card heading in display type.
    func cardHeading() -> some View {
        font(.poCardHeading).textCase(.uppercase).accessibilityAddTraits(.isHeader)
    }
}
