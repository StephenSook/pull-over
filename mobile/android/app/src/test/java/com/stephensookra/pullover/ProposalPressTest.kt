package com.stephensookra.pullover

import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.click
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performTouchInput
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The real pairing screen, drawn and touched: what one press of Use this address accepts when
 * the question under the finger changes between finger down and finger up.
 */
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "w411dp-h2400dp-xxhdpi")   // tall, so the whole page is on screen and nothing scrolls
class ProposalPressTest {
    @get:Rule val compose = createEmptyComposeRule()

    private val first = link("10.0.0.5", "AB12")
    private val second = link("192.168.1.20", "CD34")
    private val start = PairingDraft("http://10.0.0.9:8090", "ZZ9")
    private var draft by mutableStateOf(start.opened(first).draft)
    private val accepted = mutableListOf<Proposal>()

    private fun link(host: String, code: String) =
        checkNotNull(ReadLink.read(PairingQr.VIEW, "pullover://pair?url=http%3A%2F%2F$host%3A8090&code=$code"))

    private fun show() {
        Robolectric.buildActivity(ComponentActivity::class.java).setup().get().setContent {
            PullOverTheme {
                PairingScreen(
                    draft = draft,
                    onAddress = {}, onCode = {},
                    // The same two steps as the app's own screen: the draft decides.
                    onUseScan = { shown ->
                        accepted += shown
                        draft = draft.accepted(shown)
                    },
                    onIgnoreScan = {}, error = null, replays = emptyList(), onScan = {}, onStart = {}, onReplay = {},
                )
            }
        }
        compose.waitForIdle()
    }

    private fun button() = compose.onNodeWithText("Use this address", ignoreCase = true)

    @Test fun aPressAndReleaseOnOneQuestionAcceptsThatQuestion() {
        show()
        button().performTouchInput { down(center) }
        compose.waitForIdle()
        button().performTouchInput { up() }
        compose.waitForIdle()
        // The press in this test does reach the button, so the empty result below means something.
        assertEquals(listOf(Proposal("http://10.0.0.5:8090", "AB12", byLink = true)), accepted)
        assertEquals(PairingDraft("http://10.0.0.5:8090", "AB12"), draft)
    }

    @Test fun aQuestionThatChangesWhileTheButtonIsHeldIsNotAccepted() {
        show()
        button().performTouchInput { down(center) }
        compose.waitForIdle()
        // A second link comes in while the finger is still down on the first question's button.
        val waiting = draft.opened(second).draft
        draft = waiting
        compose.waitForIdle()
        button().performTouchInput { up() }
        compose.waitForIdle()
        // The press began on the first question, so it accepts nothing. The second question waits.
        assertEquals(emptyList<Proposal>(), accepted)
        assertEquals(waiting, draft)
        assertEquals("http://10.0.0.9:8090" to "ZZ9", draft.address to draft.code)
        // A new press, begun on the button of the second question, accepts the second.
        button().performTouchInput { click() }
        compose.waitForIdle()
        assertEquals(listOf(Proposal("http://192.168.1.20:8090", "CD34", byLink = true)), accepted)
        assertEquals(PairingDraft("http://192.168.1.20:8090", "CD34"), draft)
    }
}
