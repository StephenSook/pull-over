package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

internal val sample = """
    {"v":1,"seq":1042,"boot_id":"b7f3c2a1","state":"SIREN","since_ms":1830,
    "age_ms":64,"pattern":"wail","trend":"closer","ref":"OK","ai":"ON",
    "side":"right","source":"LIVE","procs":{"mic":12345,"pullover":12351},
    "qnx":"QNX qnxqemu 8.0.0 x86_64"}
""".trimIndent()

class ProtocolTest {
    private val siren = Protocol.state(sample)
    private val listening = siren.copy(warning = Warning.LISTENING)

    @Test fun parsesProtocolFrame() {
        assertEquals(
            StateFrame(
                1042L, "b7f3c2a1", Warning.SIREN, 1830L, 64L, Pattern.wail,
                Trend.closer, Reference.OK, Ai.ON, Side.right, Source.LIVE,
                mapOf("mic" to 12345L, "pullover" to 12351L), "QNX qnxqemu 8.0.0 x86_64",
            ),
            siren,
        )
    }

    @Test fun refusesMalformedJsonAndInvalidFields() {
        for (invalid in listOf(
            "{",
            sample + "{}",
            sample.replace("\"SIREN\"", "SIREN"),
            sample.replace("\"SIREN\"", "\"CLEAR\""),
            sample.replace("\"age_ms\":64", "\"age_ms\":\"64\""),
            sample.replace("\"age_ms\":64", "\"age_ms\":64.2"),
            sample.replace("\"boot_id\":\"b7f3c2a1\"", "\"boot_id\":null"),
        )) {
            assertThrows(ProtocolError::class.java) { Protocol.state(invalid) }
        }
    }

    @Test fun refusesUnknownVersion() {
        val error = assertThrows(ProtocolError::class.java) {
            Protocol.state(sample.replace("\"v\":1", "\"v\":2"))
        }
        assertEquals("Unsupported protocol version", error.message)
    }

    @Test fun losesLinkAt1500MillisecondsOfSilence() {
        val tracker = StateLink(0)
        tracker.state(siren, 100)
        assertEquals(Link.STATE, tracker.expire(1599).link)
        assertEquals(Link.LOST, tracker.expire(1600).link)
        assertNull(tracker.view.frame)
    }

    @Test fun heartbeatRenewsTheDeadlineAndClearsLinkLostOnTheSameStream() {
        val tracker = StateLink(0)
        tracker.state(siren, 100)
        tracker.heartbeat(1599)
        assertEquals(Link.STATE, tracker.expire(3098).link)
        assertEquals(Link.LOST, tracker.expire(3099).link)
        assertNull(tracker.view.frame)
        // The stream never closed, so no change can have been missed.
        assertEquals(DriveView(Link.STATE, siren), tracker.heartbeat(3200))
        assertEquals(LinkMemory(3200, frameAtMs = 100), tracker.memory)
    }

    @Test fun aFrameIdenticalToTheLastOneClearsLinkLost() {
        val tracker = StateLink(0)
        tracker.state(listening, 10)
        assertEquals(Link.LOST, tracker.expire(1510).link)
        assertNull(tracker.view.frame)
        assertEquals(DriveView(Link.STATE, listening), tracker.state(listening, 1520))
        // since_ms in a resend was counted from the first arrival.
        assertEquals(LinkMemory(1520, frameAtMs = 10), tracker.memory)
    }

    @Test fun aClosedStreamShowsConnectingAndNeverAStaleState() {
        val tracker = StateLink(0)
        tracker.state(siren.copy(source = Source.REPLAY), 10)
        // The state is no longer current. The source label stays.
        assertEquals(DriveView(Link.CONNECTING, source = Source.REPLAY), tracker.closed(500))
        assertEquals(Link.CONNECTING, tracker.expire(1509).link)
        // Silence is counted from the last frame, not from the close.
        assertEquals(Link.LOST, tracker.expire(1510).link)
        assertEquals(Link.LOST, tracker.opened(1600).link)
        // A heartbeat on the new stream shows the link is alive. It can not prove what the state is.
        assertEquals(DriveView(Link.CONNECTING, source = Source.REPLAY), tracker.heartbeat(2100))
        assertNull(tracker.view.frame)
        val resent = siren.copy(source = Source.REPLAY)
        assertEquals(DriveView(Link.STATE, resent, Source.REPLAY), tracker.state(resent, 2200))
    }

    @Test fun heartbeatsOnAStreamWithNoStateKeepConnecting() {
        val tracker = StateLink(0)
        tracker.state(siren, 0)
        tracker.closed(100)
        tracker.opened(200)
        for (at in listOf(500L, 1300L, 2100L, 2900L)) assertEquals(Link.CONNECTING, tracker.heartbeat(at).link)
        assertEquals(Link.CONNECTING, tracker.expire(4399).link)
        assertEquals(Link.LOST, tracker.expire(4400).link)
        // The siren that was on show when the link broke is recalled with its age, not shown as current.
        assertEquals(LinkMemory(2_900, lastAlert = Recall(Warning.SIREN, 0, Source.LIVE)), tracker.memory)

        val fresh = StateLink(0)
        assertEquals(Link.CONNECTING, fresh.heartbeat(1000).link)
        assertEquals(1L, fresh.remainingMs(2499))
        assertEquals(Link.LOST, fresh.expire(2500).link)
        assertEquals(Link.CONNECTING, fresh.heartbeat(2600).link)
    }

    @Test fun linkErrorHoldsThroughSilenceAndLaterFramesOnTheSameStream() {
        val tracker = StateLink(0)
        tracker.state(siren, 0)
        assertEquals(Link.ERROR, tracker.error(100).link)
        assertEquals(Link.ERROR, tracker.expire(1600).link)
        assertEquals(Link.ERROR, tracker.expire(60_000).link)
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 60_100).link)
        assertEquals(Link.ERROR, tracker.heartbeat(60_200).link)
        assertNull(tracker.view.frame)
    }

    @Test fun everyLinkErrorTellsTheClientToCloseThatStream() {
        val causes = listOf<(StateLink) -> DriveView>(
            { it.error(100) },
            { it.state(siren.copy(sequence = 1041), 100) },
            { it.state(siren.copy(warning = Warning.LISTENING), 100) },
            { it.state(siren.copy(bootId = "c0ffee00", sequence = 1), 50); it.state(siren, 100) },
        )
        for (cause in causes) {
            val tracker = StateLink(0)
            tracker.state(siren, 0)
            assertFalse(tracker.refusesStream)
            assertEquals(Link.ERROR, cause(tracker).link)
            assertTrue(tracker.refusesStream)
            tracker.heartbeat(200)
            tracker.state(siren.copy(sequence = 1043), 300)
            tracker.expire(5_000)
            assertTrue(tracker.refusesStream)
            assertEquals(Link.ERROR, tracker.closed(5_100).link)
            // The error still shows on the new stream, but that stream is read.
            assertEquals(Link.ERROR, tracker.opened(5_150).link)
            assertFalse(tracker.refusesStream)
            assertEquals(Link.ERROR, tracker.heartbeat(5_200).link)
            assertFalse(tracker.refusesStream)
        }
        // A lost link is not an error: the stream stays open for the heartbeat that clears it.
        val quiet = StateLink(0)
        quiet.state(siren, 0)
        assertEquals(Link.LOST, quiet.expire(1_500).link)
        assertFalse(quiet.refusesStream)
    }

    @Test fun linkErrorClearsOnlyOnAValidFrameFromANewConnection() {
        val tracker = StateLink(0)
        tracker.state(siren, 0)
        tracker.error(100)
        assertEquals(Link.ERROR, tracker.closed(200).link)
        assertEquals(Link.ERROR, tracker.opened(250).link)
        assertEquals(Link.ERROR, tracker.heartbeat(300).link)
        assertEquals(Link.ERROR, tracker.expire(4_000).link)
        // The new connection sends bad data too: an older seq with the same boot_id.
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1041), 4_100).link)
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 4_200).link)
        tracker.closed(4_300)
        // Closing alone is not enough: only a frame on a stream that opened after the error counts.
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 4_350).link)
        tracker.opened(4_380)
        val next = siren.copy(sequence = 1043)
        assertEquals(DriveView(Link.STATE, next), tracker.state(next, 4_400))
    }

    @Test fun aResendOfTheLastFrameOnANewConnectionClearsLinkError() {
        val tracker = StateLink(0)
        tracker.state(listening, 0)
        tracker.error(100)
        assertEquals(Link.ERROR, tracker.state(listening, 150).link)
        tracker.closed(200)
        tracker.opened(500)
        assertEquals(DriveView(Link.STATE, listening), tracker.state(listening, 600))
    }

    @Test fun aBridgeWithoutStateDoesNotRetireTheCurrentBootOrResetItsSequence() {
        val tracker = StateLink(0)
        val down = siren.copy(bootId = "none", warning = Warning.STATE_DOWN, sequence = 1)
        tracker.state(siren, 0)
        assertEquals(down, tracker.state(down, 100).frame)
        assertEquals(down, tracker.heartbeat(200).frame)
        val next = siren.copy(sequence = siren.sequence + 1)
        assertEquals(next, tracker.state(next, 300).frame)
        assertEquals(down, tracker.state(down, 400).frame)
        assertEquals(Link.ERROR, tracker.state(siren, 500).link)
        tracker.opened(600)
        val reboot = siren.copy(bootId = "new", sequence = 1)
        assertEquals(reboot, tracker.state(reboot, 700).frame)
        assertEquals(Link.ERROR, tracker.state(next, 800).link)
    }

    @Test fun keepsSequenceAcrossLossAndStartsOverOnNewBoot() {
        val tracker = StateLink(0)
        tracker.state(siren, 1)
        tracker.expire(1501)
        assertEquals(Link.ERROR, tracker.state(listening.copy(sequence = 1041), 1600).link)
        assertNull(tracker.view.frame)
        tracker.closed(1610)
        tracker.opened(1620)
        val current = listening.copy(bootId = "new", sequence = 1, warning = Warning.RESTARTING)
        assertEquals(current, tracker.state(current, 1650).frame)
        // A frame from the boot that ended is bad data.
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 1700).link)
        tracker.closed(1710)
        tracker.opened(1720)
        assertEquals(Link.STATE, tracker.state(current.copy(sequence = 7), 1800).link)
    }

    @Test fun exactDuplicateConfirmsTheStateAndConflictingDuplicateIsError() {
        val tracker = StateLink(0)
        tracker.state(siren, 5)
        assertEquals(siren, tracker.state(siren, 1400).frame)
        assertEquals(LinkMemory(1400, frameAtMs = 5), tracker.memory)
        assertEquals(siren, tracker.expire(2000).frame)
        assertEquals(Link.ERROR, tracker.state(listening, 2100).link)
    }

    @Test fun errorAndLostKeepReplayAndMixedLabels() {
        for (source in listOf(Source.REPLAY, Source.MIXED)) {
            val broken = StateLink(0)
            broken.state(siren.copy(source = source), 0)
            assertEquals(DriveView(Link.ERROR, source = source), broken.error(1))
            assertEquals(DriveView(Link.ERROR, source = source), broken.expire(1501))
            val silent = StateLink(0)
            silent.state(siren.copy(source = source), 0)
            assertEquals(DriveView(Link.LOST, source = source), silent.expire(1500))
        }
    }

    @Test fun waitsLongerBeforeEachReconnectAfterRepeatedFailuresUpToTwoSeconds() {
        val retry = RetryWait()
        // No stream at all, or a stream that gave nothing: 250 ms, doubling to 2,000 ms.
        assertEquals(listOf(250L, 500L, 1_000L, 2_000L, 2_000L), List(5) { retry.ended(failed = false) })
        // A stream that kept a state current for 5 s starts the wait over.
        fun stream(start: Long, lastGoodAfterMs: Long, failed: Boolean = false): Long {
            retry.seen(Link.CONNECTING, start)
            retry.seen(Link.STATE, start + 10)
            // A heartbeat each second, so the link never passes the 1,500 ms LINK LOST deadline.
            for (after in 1_000L until lastGoodAfterMs step 1_000) retry.seen(Link.STATE, start + 10 + after)
            retry.seen(Link.STATE, start + 10 + lastGoodAfterMs)
            return retry.ended(failed)
        }
        assertEquals(250L, stream(10_000, 5_000))
        assertEquals(250L, stream(20_000, 60_000))
        // Just under 5 s is not healthy, and neither is a healthy stream that ended in LINK ERROR.
        assertEquals(500L, stream(90_000, 4_999))
        assertEquals(1_000L, stream(100_000, 9_000, failed = true))
        assertEquals(250L, stream(120_000, 5_000))
    }

    @Test fun theFiveHealthySecondsMustBeUnbrokenByLinkLost() {
        val retry = RetryWait()
        repeat(4) { retry.ended(failed = false) }      // the wait is at 2,000 ms
        // A frame, then a heartbeat every 2,500 ms: each gap passes the 1,500 ms LINK LOST deadline.
        // The state was current at 0, 2,500 and 5,000 ms, but never for 5 s in one piece.
        retry.seen(Link.CONNECTING, 0)
        retry.seen(Link.STATE, 0)
        retry.seen(Link.STATE, 2_500)
        retry.seen(Link.STATE, 5_000)
        assertEquals(2_000L, retry.ended(failed = false))
        // A gap of exactly 1,500 ms is LINK LOST too. The count starts again at the heartbeat after it.
        retry.seen(Link.STATE, 10_000)
        for (at in 11_000L..14_000L step 1_000) retry.seen(Link.STATE, at)
        retry.seen(Link.STATE, 15_500)
        retry.seen(Link.STATE, 16_000)
        assertEquals(2_000L, retry.ended(failed = false))
        // After a gap, 5 s of contact with no gap is healthy again: 2,500 to 7,500 ms here.
        retry.seen(Link.STATE, 20_000)
        for (at in 22_500L..27_500L step 1_000) retry.seen(Link.STATE, at)
        assertEquals(250L, retry.ended(failed = false))
        // LINK ERROR or CONNECTING inside the window starts the count again as well.
        repeat(3) { retry.ended(failed = false) }      // back at 2,000 ms
        retry.seen(Link.STATE, 30_000)
        for (at in 31_000L..33_000L step 1_000) retry.seen(Link.STATE, at)
        retry.seen(Link.CONNECTING, 33_500)
        for (at in 34_000L..37_000L step 1_000) retry.seen(Link.STATE, at)
        assertEquals(2_000L, retry.ended(failed = false))
    }

    @Test fun oneFrameThenAReadTimeoutDoesNotLoopAtTheShortestWait() {
        val retry = RetryWait()
        val waits = List(6) { round ->
            val start = round * 10_000L
            retry.seen(Link.CONNECTING, start)
            // One valid frame, then nothing until the read times out 3 s later.
            retry.seen(Link.STATE, start + 20)
            retry.ended(failed = false)
        }
        assertEquals(listOf(250L, 500L, 1_000L, 2_000L, 2_000L, 2_000L), waits)
        // Heartbeats that can not confirm a state (LINK ERROR holds, or no state yet) do not count as health.
        retry.seen(Link.ERROR, 100_000)
        retry.seen(Link.ERROR, 100_100)
        retry.seen(Link.ERROR, 109_000)
        assertEquals(2_000L, retry.ended(failed = false))
        retry.seen(Link.CONNECTING, 120_000)
        retry.seen(Link.CONNECTING, 129_000)
        assertEquals(2_000L, retry.ended(failed = false))
    }

    @Test fun replayForcesReplaySourceAndParsesTime() {
        val replay = Protocol.replay(sample.replaceFirst("{", "{\"t_ms\":500,"))
        assertEquals(500L, replay.timeMs)
        assertEquals(siren.copy(source = Source.REPLAY), replay.frame)
    }

    @Test fun parsesBothSettingsAnswersAndRejectsWrongType() {
        assertEquals(SettingsReply(true, "changed"), Protocol.settings("""{"accepted":true,"reason":"changed"}"""))
        assertEquals(SettingsReply(false, "warning active"), Protocol.settings("""{"accepted":false,"reason":"warning active"}"""))
        assertThrows(ProtocolError::class.java) {
            Protocol.settings("""{"accepted":"false","reason":"warning active"}""")
        }
        assertThrows(ProtocolError::class.java) { Protocol.settings("""{"accepted":true}""") }
    }
}
