package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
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

    @Test fun heartbeatRenewsDeadlineUntilLinkIsLost() {
        val tracker = StateLink(0)
        tracker.state(siren, 100)
        tracker.heartbeat(1599)
        assertEquals(Link.STATE, tracker.expire(3098).link)
        assertEquals(Link.LOST, tracker.heartbeat(3099).link)
        assertEquals(Link.LOST, tracker.heartbeat(3100).link)
        assertNull(tracker.view.frame)
    }

    @Test fun neverRestoresStaleListeningAfterLossOrError() {
        val tracker = StateLink(0)
        tracker.state(listening, 10)
        tracker.expire(1510)
        assertEquals(Link.LOST, tracker.state(listening, 1520).link)
        assertNull(tracker.view.frame)
        assertEquals(Link.STATE, tracker.state(listening.copy(sequence = 1043), 1530).link)
        tracker.error(1540)
        assertEquals(Link.ERROR, tracker.state(listening.copy(sequence = 1043), 1550).link)
        assertNull(tracker.view.frame)
    }

    @Test fun keepsSequenceAcrossLossAndStartsOverOnNewBoot() {
        val tracker = StateLink(0)
        tracker.state(siren, 1)
        tracker.expire(1501)
        assertEquals(Link.ERROR, tracker.state(listening.copy(sequence = 1041), 1600).link)
        assertNull(tracker.view.frame)
        val current = listening.copy(bootId = "new", sequence = 1, warning = Warning.RESTARTING)
        assertEquals(current, tracker.state(current, 1650).frame)
        assertEquals(Link.ERROR, tracker.state(siren.copy(sequence = 1043), 1700).link)
        assertEquals(Link.STATE, tracker.state(current.copy(sequence = 7), 1800).link)
    }

    @Test fun exactDuplicateIsHeartbeatAndConflictingDuplicateIsError() {
        val tracker = StateLink(0)
        tracker.state(siren, 5)
        assertEquals(siren, tracker.state(siren, 1400).frame)
        assertEquals(siren, tracker.expire(2000).frame)
        assertEquals(Link.ERROR, tracker.state(listening, 2100).link)
    }

    @Test fun errorAndLostKeepReplayAndMixedLabels() {
        for (source in listOf(Source.REPLAY, Source.MIXED)) {
            val tracker = StateLink(0)
            tracker.state(siren.copy(source = source), 0)
            assertEquals(DriveView(Link.ERROR, source = source), tracker.error(1))
            assertEquals(DriveView(Link.LOST, source = source), tracker.expire(1501))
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
