package com.stephensookra.pullover

import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onFirst
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "w411dp-h900dp-xxhdpi")
class WarningScreenTest {
    @get:Rule val compose = createEmptyComposeRule()

    @Test fun aPatternChangeOnTheSameSideUpdatesTheSpokenWarning() {
        var frame by mutableStateOf(Protocol.state(sample))
        fun screen() = Presenter.screen(DriveView(Link.STATE, frame), LinkMemory(0), 0)
        Robolectric.buildActivity(ComponentActivity::class.java).setup().get().setContent {
            PullOverTheme { WarningScreen(screen(), night = false) }
        }
        val first = screen().announcement
        compose.onAllNodesWithContentDescription(first).onFirst().assertExists()
        compose.runOnIdle { frame = frame.copy(pattern = Pattern.none) }
        compose.onAllNodesWithContentDescription(first).assertCountEquals(0)
        compose.onAllNodesWithContentDescription(screen().announcement).onFirst().assertExists()
    }
}
