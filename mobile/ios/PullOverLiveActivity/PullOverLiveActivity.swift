import ActivityKit
import SwiftUI
import WidgetKit

@main
struct PullOverLiveActivityBundle: WidgetBundle {
    var body: some Widget {
        PullOverLiveActivityWidget()
    }
}

struct PullOverLiveActivityWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: PullOverActivityAttributes.self) { context in
            LockScreenView(context: context)
                // An explicit neutral tint: with nil, iOS kept the red siren
                // tint on the stale card, which overstated an old state.
                .activityBackgroundTint(context.state.tone == "alert" && !context.isStale
                    ? ToneStyle.sirenBackground
                    : Color(uiColor: .secondarySystemBackground))
                .activitySystemActionForegroundColor(.primary)
        } dynamicIsland: { context in
            let shown = Shown(context: context)
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Image(systemName: shown.symbol)
                        .font(.title)
                        .foregroundStyle(shown.color)
                        .accessibilityHidden(true)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    if let label = context.state.sourceLabel {
                        SourceTag(label: label)
                    }
                }
                DynamicIslandExpandedRegion(.center) {
                    Text(shown.headline)
                        .font(.title2.bold())
                        .foregroundStyle(shown.color)
                        .lineLimit(1)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(spacing: 4) {
                        if let side = shown.side {
                            Label(shown.detail ?? "", systemImage: side == "left" ? "arrow.left" : "arrow.right")
                                .font(.headline)
                        } else if let detail = shown.detail {
                            Text(detail).font(.subheadline)
                        }
                        if let age = shown.age {
                            Text(age).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            } compactLeading: {
                Image(systemName: shown.symbol)
                    .foregroundStyle(shown.color)
                    .accessibilityLabel(shown.headline)
            } compactTrailing: {
                Text(shown.compactWord)
                    .font(.caption.bold())
                    .foregroundStyle(shown.color)
            } minimal: {
                Image(systemName: shown.symbol)
                    .foregroundStyle(shown.color)
                    .accessibilityLabel(shown.headline)
            }
        }
    }
}

/// What to draw, with the stale rule applied: when the app has stopped
/// updating, the activity says so instead of showing an old state as current.
private struct Shown {
    let headline: String
    let detail: String?
    let symbol: String
    let color: Color
    let side: String?
    let age: String?
    let compactWord: String

    init(context: ActivityViewContext<PullOverActivityAttributes>) {
        let state = context.state
        if context.isStale {
            headline = "Not updating"
            detail = "Open Pull Over. Watch the dash."
            symbol = "antenna.radiowaves.left.and.right.slash"
            color = ToneStyle.color("muted")
            side = nil
            age = nil
            compactWord = "Stale"
        } else {
            headline = state.headline
            detail = state.detail
            symbol = state.symbol
            color = ToneStyle.color(state.tone)
            side = state.tone == "alert" ? state.pullOverSide : nil
            age = state.ageText
            compactWord = state.tone == "alert" ? "SIREN" : state.headline
        }
    }
}

private struct LockScreenView: View {
    let context: ActivityViewContext<PullOverActivityAttributes>

    var body: some View {
        let shown = Shown(context: context)
        let siren = context.state.tone == "alert" && !context.isStale
        HStack(spacing: 14) {
            Image(systemName: siren ? (shown.side == "left" ? "arrow.left.circle.fill" : "arrow.right.circle.fill") : shown.symbol)
                .font(.system(size: 40, weight: .bold))
                .foregroundStyle(siren ? .white : shown.color)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                HStack {
                    Text(shown.headline)
                        .font(.title2.bold())
                        .foregroundStyle(siren ? .white : shown.color)
                    Spacer(minLength: 4)
                    if let label = context.state.sourceLabel {
                        SourceTag(label: label)
                    }
                }
                if let detail = shown.detail {
                    Text(detail)
                        .font(.headline)
                        .foregroundStyle(siren ? .white : .primary)
                }
                HStack {
                    Text(context.attributes.driveName)
                    if let age = shown.age {
                        Text(age)
                    }
                }
                .font(.caption)
                .foregroundStyle(siren ? .white.opacity(0.9) : .secondary)
            }
        }
        .padding()
        .accessibilityElement(children: .combine)
    }
}

private struct SourceTag: View {
    let label: String

    var body: some View {
        Text(label)
            .font(.caption.bold())
            .foregroundStyle(.black)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(ToneStyle.replayBackground, in: Capsule())
            .accessibilityLabel("\(label) data, not live")
    }
}
