package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class EpisodesTest {
    private val siren = Protocol.state(sample)
    private val listening = siren.copy(warning = Warning.LISTENING, pattern = Pattern.none)

    /** One drive: the link rules give the views, as in the app, and the log writes are kept. */
    private class Drive {
        private var ids = 0
        val link = StateLink(0)
        val episodes = SirenEpisodes { (++ids).toString() }

        /** Every log write as entry id to duration in ms. */
        val writes = mutableListOf<Pair<String, Long>>()

        private fun feed(view: DriveView?, now: Long, fromState: Boolean = false): DriveView? {
            episodes.update(view, now, 1_700_000_000_000 + now, fromState) { it.source.name }
                .forEach { writes += it.episode.id to it.durationMs }
            return view
        }
        fun open(now: Long) = feed(link.opened(now), now)
        fun state(frame: StateFrame, now: Long) = feed(link.state(frame, now), now, fromState = true)
        fun heartbeat(now: Long) = feed(link.heartbeat(now), now)
        fun close(now: Long) = feed(link.closed(now), now)
        fun tick(now: Long) = feed(link.expire(now), now)
        fun end(now: Long) = feed(null, now)
    }

    @Test fun oneSirenIsOneEntryAndAStateFrameFromTheCarEndsIt() {
        val drive = Drive()
        drive.open(0)
        drive.state(listening.copy(sequence = 1), 500)
        assertEquals(emptyList<Pair<String, Long>>(), drive.writes)
        drive.state(siren.copy(sequence = 2), 1_000)
        drive.heartbeat(1_400)
        drive.state(siren.copy(sequence = 3), 1_800)
        drive.state(listening.copy(sequence = 4), 2_500)
        assertEquals(listOf("1" to 0L, "1" to 800L, "1" to 1_500L), drive.writes)
        assertNull(drive.episodes.active)
        // The car said the first siren ended, so the next one is a new entry however soon it comes.
        drive.state(siren.copy(sequence = 5), 3_000)
        assertEquals("2" to 0L, drive.writes.last())
        assertEquals(1_700_000_003_000, drive.episodes.active?.startedWallMs)
    }

    @Test fun aStreamBlipDoesNotSplitOneSirenIntoTwoEntries() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 1), 1_000)
        // The stream ends. The screen shows CONNECTING, not SIREN, and no siren is on record as current.
        assertEquals(Link.CONNECTING, drive.close(2_000)?.link)
        assertNull(drive.episodes.active)
        assertEquals(Link.CONNECTING, drive.open(2_300)?.link)
        // The siren is back on the same boot 1.6 s after the phone last knew it: the same entry goes on.
        assertEquals(Warning.SIREN, drive.state(siren.copy(sequence = 2), 2_600)?.frame?.warning)
        assertEquals(listOf("1" to 0L, "1" to 1_600L), drive.writes)

        // Silence past 1,500 ms shows LINK LOST. A heartbeat brings the siren back: still the same entry.
        assertEquals(Link.LOST, drive.tick(4_100)?.link)
        assertNull(drive.episodes.active)
        assertEquals(Warning.SIREN, drive.heartbeat(5_000)?.frame?.warning)
        assertEquals("1", drive.episodes.active?.id)
        drive.state(siren.copy(sequence = 3), 5_200)
        assertEquals("1" to 4_200L, drive.writes.last())

        // Exactly 10 s after the phone last knew the siren is still the same siren.
        drive.close(5_300)
        drive.open(15_100)
        drive.state(siren.copy(sequence = 4), 15_200)
        assertEquals("1" to 14_200L, drive.writes.last())
        assertEquals(1_700_000_001_000, drive.episodes.active?.startedWallMs)
    }

    @Test fun aSirenAfterMoreThanTenSecondsIsANewEntry() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 1), 1_000)
        drive.close(1_100)
        drive.open(10_900)
        drive.state(siren.copy(sequence = 2), 11_001)
        assertEquals(listOf("1" to 0L, "2" to 0L), drive.writes)
    }

    @Test fun aSirenOnAnotherBootIsANewEntry() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 9), 1_000)
        drive.close(1_100)
        drive.open(1_500)
        drive.state(siren.copy(sequence = 1, bootId = "c0ffee00"), 2_000)
        assertEquals(listOf("1" to 0L, "2" to 0L), drive.writes)
    }

    @Test fun switchingSourceDuringASirenClosesOneEntryAndStartsAnother() {
        val drive = Drive()
        drive.state(siren.copy(sequence = 1, source = Source.REPLAY), 0)
        drive.state(siren.copy(sequence = 2, source = Source.MIXED), 400)
        assertEquals(listOf("1" to 0L, "1" to 400L, "2" to 0L), drive.writes)
        assertEquals(Source.MIXED, drive.episodes.active?.source)
    }

    @Test fun aSirenWithAnotherSourceIsANewEntryEvenRightAfterABlip() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 1, source = Source.LIVE), 1_000)
        drive.close(1_500)
        drive.open(1_800)
        // Same boot, 1 s later, no state in between: only the source differs. An entry has one source label.
        drive.state(siren.copy(sequence = 2, source = Source.MIXED), 2_000)
        assertEquals(listOf("1" to 0L, "2" to 0L), drive.writes)
        assertEquals(Source.MIXED, drive.episodes.active?.source)
        assertEquals("MIXED", drive.episodes.active?.label)
    }

    @Test fun aSirenAfterTheCarSaidTheLastOneEndedIsANewEntryEvenAcrossABlip() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 1), 1_000)
        drive.close(1_500)
        drive.open(1_800)
        // The car says LISTENING in between: the first siren is over.
        drive.state(listening.copy(sequence = 2), 2_000)
        drive.state(siren.copy(sequence = 3), 3_000)
        // The break gives no proof the first siren lasted past its last frame, so its length stays as written.
        assertEquals(listOf("1" to 0L, "2" to 0L), drive.writes)
    }

    @Test fun aSirenInTheNextDriveIsANewEntry() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 1), 1_000)
        drive.end(1_200)
        assertNull(drive.episodes.active)
        drive.state(siren.copy(sequence = 2), 1_500)
        assertEquals(listOf("1" to 0L, "2" to 0L), drive.writes)
    }

    @Test fun aSirenThatNeverComesBackKeepsTheLengthOfItsLastFrame() {
        val drive = Drive()
        drive.open(0)
        drive.state(siren.copy(sequence = 1), 1_000)
        drive.state(siren.copy(sequence = 2), 1_500)
        drive.close(2_000)
        drive.tick(3_000)
        drive.open(4_000)
        drive.heartbeat(4_100)
        drive.end(60_000)
        assertEquals(listOf("1" to 0L, "1" to 500L), drive.writes)
    }
}
