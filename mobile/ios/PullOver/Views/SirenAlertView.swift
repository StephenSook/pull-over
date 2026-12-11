import PullOverCore
import SwiftUI

/// Full screen while SIREN lasts. White on deep red, a large arrow for the
/// side, and the word SIREN. The border pulses once a second at most (well
/// under 3 flashes a second) and not at all with Reduce Motion on.
struct SirenAlertView: View {
    let object: CarState
    let sourceLabel: String?
    let sourceNote: String?

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.verticalSizeClass) private var verticalSizeClass
    @ScaledMetric(relativeTo: .largeTitle) private var arrowSize: CGFloat = 150
    @State private var pulse = false

    static let pulseSeconds = 1.0

    var body: some View {
        let arrow = object.side == .left ? "arrow.left.circle.fill" : "arrow.right.circle.fill"
        ZStack {
            ToneStyle.sirenBackground.ignoresSafeArea()

            VStack(spacing: 0) {
                if let sourceLabel {
                    SourceBanner(label: sourceLabel, note: sourceNote)
                }
                Spacer(minLength: 8)
                let layout = verticalSizeClass == .compact
                    ? AnyLayout(HStackLayout(spacing: 32))
                    : AnyLayout(VStackLayout(spacing: 20))
                layout {
                    Image(systemName: arrow)
                        .font(.system(size: arrowSize, weight: .bold))
                        .accessibilityHidden(true)
                    VStack(spacing: 10) {
                        HStack(spacing: 12) {
                            Image(systemName: "light.beacon.max.fill")
                                .accessibilityHidden(true)
                            Text("SIREN")
                        }
                        .font(.system(size: 56, weight: .black))
                        .minimumScaleFactor(0.5)
                        .lineLimit(1)
                        Text(Presenter.sideInstruction(object.side))
                            .font(.largeTitle.weight(.bold))
                            .multilineTextAlignment(.center)
                    }
                }
                .padding(.horizontal)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Siren. \(Presenter.sideInstruction(object.side)).")
                .accessibilityAddTraits(.isHeader)

                Spacer(minLength: 8)

                VStack(spacing: 4) {
                    ForEach(Presenter.liveLabels(object), id: \.self) { label in
                        Text(label)
                    }
                }
                .font(.callout.weight(.medium))
                .foregroundStyle(.white.opacity(0.92))
                .accessibilityElement(children: .combine)
                .padding(.horizontal)
                .padding(.bottom, 24)
            }
            .foregroundStyle(.white)
        }
        .overlay {
            RoundedRectangle(cornerRadius: 0)
                .strokeBorder(.white, lineWidth: 10)
                .opacity(reduceMotion ? 0.6 : (pulse ? 0.9 : 0.15))
                .ignoresSafeArea()
                .accessibilityHidden(true)
        }
        .onAppear {
            guard !reduceMotion else { return }
            withAnimation(.easeInOut(duration: Self.pulseSeconds / 2).repeatForever(autoreverses: true)) {
                pulse = true
            }
        }
    }
}
