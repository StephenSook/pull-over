package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.security.MessageDigest

/** The demo drive plays a real recorded QNX run, byte for byte as the QNX lane recorded it. */
class ReplayAssetTest {
    private val folder = File("../../shared/replays")
    private val file = File(folder, "wow-siren-under-music.jsonl")

    @Test fun theBundledDemoIsTheRecordedQnxRunByteForByte() {
        // The app bundles this folder as its replay assets (see assets.directories in build.gradle.kts).
        assertTrue(File("build.gradle.kts").readText().contains("assets.directories.add(\"../../shared\")"))
        assertEquals(listOf("wow-siren-under-music.jsonl"), folder.list().orEmpty().sorted())
        // No hand-made placeholder, and never a run kept only because it shows the flicker defect.
        assertEquals(emptyList<String>(), folder.list().orEmpty().filter { "PLACEHOLDER" in it || "flicker" in it })
        // origin/lane/qnx-core commit 7395026, evidence/replays/wow-siren-under-music.jsonl.
        val sha256 = MessageDigest.getInstance("SHA-256").digest(file.readBytes()).joinToString("") { "%02x".format(it) }
        assertEquals("8c8c7ffda928bb7a9c09ae65ac9ba8464dbc540cc78727f6b9f266b928807649", sha256)
        // When the recording is also in this checkout's evidence folder, it must be the same bytes.
        val evidence = File("../../../evidence/replays/wow-siren-under-music.jsonl")
        if (evidence.exists()) assertTrue(evidence.readBytes().contentEquals(file.readBytes()))
    }

    @Test fun theAppReadsEveryRecordedFrameAndShowsEachAsReplay() {
        val lines = file.readLines().filter(String::isNotBlank)
        val frames = lines.map(Protocol::replay)
        assertEquals(lines.size, frames.size)
        assertTrue("frames: ${frames.size}", frames.size >= 40)
        // Time runs forward from 0, as the player needs.
        assertEquals(0L, frames.first().timeMs)
        assertEquals(frames.map { it.timeMs }.sorted(), frames.map { it.timeMs })
        // Every frame is shown as REPLAY, whatever the file says. The file's first objects say LIVE
        // (a label defect of that QNX build): the app does not pass that word on.
        assertEquals(setOf(Source.REPLAY), frames.map { it.frame.source }.toSet())
        assertEquals(Source.LIVE, frames.first().recorded)
        assertEquals(setOf(Source.LIVE, Source.REPLAY, Source.MIXED), frames.map { it.recorded }.toSet())
        // The run holds a siren, and the link reads it from end to end with no LINK ERROR.
        assertTrue(frames.any { it.frame.warning == Warning.SIREN })
        val link = StateLink(0)
        link.opened(0)
        for (item in frames) {
            val view = link.state(item.frame, item.timeMs)
            assertEquals("t_ms ${item.timeMs}", Link.STATE, view.link)
        }
    }
}
