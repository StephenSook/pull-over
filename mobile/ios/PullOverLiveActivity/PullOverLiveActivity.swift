import ActivityKit
import SwiftUI
import WidgetKit

@main
struct PullOverLiveActivityBundle: WidgetBundle {
    var body: some Widget {
        PullOverLiveActivityWidget()
    }
}

/// The lock screen card and the Dynamic Island for a drive. The drawings are
/// in Shared/Design/ActivityViews.swift; a stale activity says "NOT UPDATING"
/// in the grey link tone and never keeps an old state on screen.
struct PullOverLiveActivityWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: PullOverActivityAttributes.self) { context in
            let shown = ActivityShown(state: context.state, isStale: context.isStale)
            ActivityLockScreenView(shown: shown, driveName: context.attributes.driveName)
                .activityBackgroundTint(StatePalette.dynamicGround(tone: shown.tone))
                .activitySystemActionForegroundColor(.primary)
        } dynamicIsland: { context in
            let shown = ActivityShown(state: context.state, isStale: context.isStale)
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    ActivityIslandShape(shown: shown, size: 44)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    ActivityIslandTrailing(shown: shown)
                }
                DynamicIslandExpandedRegion(.center) {
                    ActivityIslandCenter(shown: shown)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    ActivityIslandBottom(shown: shown)
                }
            } compactLeading: {
                ActivityIslandShape(shown: shown, size: 22)
            } compactTrailing: {
                ActivityIslandCompactWord(shown: shown)
            } minimal: {
                ActivityIslandShape(shown: shown, size: 20)
                    .accessibilityLabel(shown.spoken)
            }
            .keylineTint(shown.isAlert ? StatePalette.alertRed : nil)
        }
    }
}
