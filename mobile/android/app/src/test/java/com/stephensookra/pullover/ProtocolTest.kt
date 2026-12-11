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

    @Test fun afterAReconnectOnlyAStateFrameClearsLinkLost() {
        val tracker = StateLink(0)
        tracker.state(listening, 10)
        tracker.closed(500)
        assertEquals(Link.LOST, tracker.expire(1510).link)
        // A heartbeat on the new stream can not prove what the state is.
        assertEquals(Link.LOST, tracker.heartbeat(2100).link)
        assertNull(tracker.view.frame)
        assertEquals(DriveView(Link.STATE, listening), tracker.state(listening, 2200))
    }

    @Test fun heartbeatsOnANewStreamDoNotHoldTheLastState() {
        val tracker = StateLink(0)
        tracker.state(siren, 0)
        tracker.closed(100)
        for (at in listOf(500L, 900L, 1300L)) assertEquals(Link.STATE, tracker.heartbeat(at).link)
        assertEquals(Link.STATE, tracker.expire(1599).link)
        assertEquals(Link.LOST, tracker.heartbeat(1600).link)

        val fresh = StateLink(0)
        assertEquals(Link.CONNECTING, fresh.heartbeat(1000).link)
        assertEquals(1L, fresh.remainingMs(1499))
        assertEquals(Link.LOST, fresh.heartbeat(1500).link)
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
            // The error still shows after the close, but the new stream is read.
            assertEquals(Link.ERROR, tracker.closed(5_100).link)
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
        assertEquals(Link.ERROR, tracker.heartbeat(300).link)
        assertEquals(Link.ERROR, tracker.expire(4_000).link)
        // The new connection sends bad data too: an older seq with the same boot_id.
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1041), 4_100).link)
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 4_200).link)
        tracker.closed(4_300)
        val next = siren.copy(sequence = 1043)
        assertEquals(DriveView(Link.STATE, next), tracker.state(next, 4_400))
    }

    @Test fun aResendOfTheLastFrameOnANewConnectionClearsLinkError() {
        val tracker = StateLink(0)
        tracker.state(listening, 0)
        tracker.error(100)
        assertEquals(Link.ERROR, tracker.state(listening, 150).link)
        tracker.closed(200)
        assertEquals(DriveView(Link.STATE, listening), tracker.state(listening, 600))
    }

    @Test fun keepsSequenceAcrossLossAndStartsOverOnNewBoot() {
        val tracker = StateLink(0)
        tracker.state(siren, 1)
        tracker.expire(1501)
        assertEquals(Link.ERROR, tracker.state(listening.copy(sequence = 1041), 1600).link)
        assertNull(tracker.view.frame)
        tracker.closed(1610)
        val current = listening.copy(bootId = "new", sequence = 1, warning = Warning.RESTARTING)
        assertEquals(current, tracker.state(current, 1650).frame)
        // A frame from the boot that ended is bad data.
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 1700).link)
        tracker.closed(1710)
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
