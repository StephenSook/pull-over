import PullOverCore
import SwiftUI

/// The big state: one symbol, one word, one line. Shape and words carry the
/// meaning; the tone colour only adds to them.
struct StateCard: View {
    let screen: ScreenText
    @ScaledMetric(relativeTo: .largeTitle) private var symbolSize: CGFloat = 72

    var body: some View {
        let color = ToneStyle.color(screen.tone.rawValue)
        VStack(spacing: 12) {
            Image(systemName: screen.symbol)
                .font(.system(size: symbolSize, weight: .bold))
                .foregroundStyle(color)
                .accessibilityHidden(true)
            Text(screen.headline)
                .font(.largeTitle.weight(.heavy))
                .foregroundStyle(color)
                .multilineTextAlignment(.center)
            if let detail = screen.detail {
                Text(detail)
                    .font(.title3.weight(.semibold))
                    .multilineTextAlignment(.center)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 28)
        .padding(.horizontal, 16)
        .background(color.opacity(0.10), in: RoundedRectangle(cornerRadius: 24))
        .overlay(RoundedRectangle(cornerRadius: 24).strokeBorder(color, lineWidth: 3))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(screen.accessibilityLabel)
        .accessibilityAddTraits(.isHeader)
    }
}

/// Small honest labels: audio age, stereo ref, AI check, pattern, trend.
struct LabelList: View {
    let labels: [String]

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(labels, id: \.self) { label in
                Text(label)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// The REPLAY or MIXED label, on every screen while it applies.
struct SourceBanner: View {
    let label: String
    let note: String?

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "play.rectangle.fill")
                .accessibilityHidden(true)
            Text(label)
                .font(.headline.weight(.heavy))
            if let note {
                Text(note)
                    .font(.footnote.weight(.semibold))
                    .lineLimit(2)
            }
            Spacer(minLength: 0)
        }
        .foregroundStyle(.black)
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .frame(maxWidth: .infinity)
        // Stay inside the safe area so the navigation title stays visible.
        .background(ToneStyle.replayBackground, ignoresSafeAreaEdges: [])
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(label). \(note ?? "Not live data.")")
    }
}

extension View {
    /// Pins the source banner under the navigation bar while a label applies.
    func sourceBanner(_ label: String?, note: String?) -> some View {
        safeAreaInset(edge: .top, spacing: 0) {
            if let label {
                SourceBanner(label: label, note: note)
            }
        }
    }
}
