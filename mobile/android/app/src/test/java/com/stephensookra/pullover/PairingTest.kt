package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class PairingTest {
    private val qr = PairingQr.parse("http://192.168.1.20:8090/?pair=A13B")

    @Test fun aScanNeverChangesTheAddressInTheField() {
        val before = PairingDraft("http://10.0.0.5:8090", code = "ZZ9")
        val after = before.scanned(qr)
        assertEquals("http://10.0.0.5:8090", after.address)
        assertEquals("ZZ9", after.code)
        assertEquals("http://192.168.1.20:8090", after.proposedAddress)
        assertEquals("A13B", after.proposedCode)
    }

    @Test fun aScanOnAnEmptyFieldLeavesItEmpty() {
        val after = PairingDraft().scanned(qr)
        assertEquals("", after.address)
        assertNull(after.code)
        assertEquals("http://192.168.1.20:8090", after.proposedAddress)
    }

    @Test fun theAddressChangesOnlyWhenThePersonAcceptsTheScan() {
        val accepted = PairingDraft("http://10.0.0.5:8090").scanned(qr).accepted()
        assertEquals(PairingDraft("http://192.168.1.20:8090", "A13B"), accepted)
        // Nothing waits: accepting again changes nothing.
        assertEquals(accepted, accepted.accepted())
    }

    @Test fun ignoringTheScanKeepsTheAddressAndDropsTheProposal() {
        val before = PairingDraft("http://10.0.0.5:8090", code = "ZZ9")
        assertEquals(before, before.scanned(qr).ignored())
    }

    @Test fun typingKeepsAWaitingScanWaitingAndDropsTheOldDashCode() {
        val typed = PairingDraft("http://10.0.0.5:8090", code = "ZZ9").scanned(qr).typed("http://10.0.0.6:8090")
        assertEquals("http://10.0.0.6:8090", typed.address)
        assertNull(typed.code)
        assertEquals("http://192.168.1.20:8090", typed.proposedAddress)
        assertEquals("A13B", typed.proposedCode)
    }

    @Test fun aSecondScanReplacesTheFirstAndStillChangesNothing() {
        val second = PairingQr.parse("pullover://pair?url=http%3A%2F%2Fdash.local%3A8090&code=B77")
        val after = PairingDraft("http://10.0.0.5:8090").scanned(qr).scanned(second)
        assertEquals("http://10.0.0.5:8090", after.address)
        assertEquals("http://dash.local:8090", after.proposedAddress)
        assertEquals("B77", after.proposedCode)
    }

    @Test fun thePairingCodeIsNeverPutInSavedStateOrStorage() {
        // Saved state outlives the app's process. The code is a secret: it stays in memory only.
        val sources = File("src/main/java/com/stephensookra/pullover").walk().filter { it.extension in setOf("kt", "java") }.toList()
        assertTrue("main sources found: ${sources.size}", sources.size >= 12)
        val lines = sources.flatMap { file -> file.readLines().map { "${file.name}: ${it.trim()}" } }
        val saved = lines.filter { "rememberSaveable" in it && "import " !in it }
        // The scan sees the saved state the app does use, so an empty result below means something.
        assertTrue("saved state lines found: ${saved.size}", saved.size >= 3)
        val secret = Regex("draft|code|pairing|proposal", RegexOption.IGNORE_CASE)
        assertEquals(emptyList<String>(), saved.filter { secret.containsMatchIn(it.substringAfter(": ")) })
        assertEquals(
            emptyList<String>(),
            lines.filter { Regex("Saver\\b|SavedStateHandle|onSaveInstanceState").containsMatchIn(it) },
        )
        // The draft has no list or bundle form to save.
        assertEquals(emptyList<String>(), PairingDraft::class.java.declaredMethods.map { it.name }.filter { it in setOf("toList", "fromList") })
        // The one thing written to preferences is the car address.
        val written = lines.filter { ".putString(" in it }
        assertEquals(1, written.size)
        assertTrue(written.single(), "putString(\"address\", address.url)" in written.single())
    }

    @Test fun checkingTheFieldShowsTheAddressTheLinkWillUse() {
        val draft = PairingDraft(" 192.168.1.5 ").scanned(qr)
        val checked = draft.checked(CarAddress.parse(draft.address))
        assertEquals("http://192.168.1.5:8090", checked.address)
        assertEquals("http://192.168.1.20:8090", checked.proposedAddress)
    }

    @Test fun aScanWithNoCodeDropsTheOldCodeWhenAccepted() {
        val bare = PairingQr.parse("http://192.168.1.20:8090")
        val waiting = PairingDraft("http://10.0.0.5:8090", code = "ZZ9").scanned(bare)
        assertEquals("ZZ9", waiting.code)
        assertNull(waiting.proposedCode)
        // The old code belonged to the old car. It never rides to the new one.
        assertEquals(PairingDraft("http://192.168.1.20:8090", null), waiting.accepted())
    }

    @Test fun saysWhatTheScanAsksForWithAndWithoutACode() {
        assertNull(PairingDraft("http://10.0.0.5:8090").proposal)
        assertEquals(
            "The QR asks for http://192.168.1.20:8090, with the code A13B. It is not in use. Check it on the dash.",
            PairingDraft().scanned(qr).proposal,
        )
        assertEquals(
            "The QR asks for http://192.168.1.20:8090, with no code, so settings stay locked. " +
                "It is not in use. Check it on the dash.",
            PairingDraft().scanned(PairingQr.parse("http://192.168.1.20:8090")).proposal,
        )
    }

    @Test fun aTypedCodeIsKeptForTheAddressAndCheckedAtStart() {
        val draft = PairingDraft("192.168.1.5").coded("K7-Q2")
        assertEquals("K7-Q2", draft.code)
        assertEquals("http://192.168.1.5:8090", draft.car().url)
        assertNull(draft.coded("").code)
        assertEquals("http://192.168.1.5:8090", draft.coded("").car().url)
        for (bad in listOf("K7 Q2", "K7_Q2", " ", "A".repeat(33))) {
            val error = assertThrows(bad, IllegalArgumentException::class.java) { draft.coded(bad).car() }
            assertEquals(bad, PairingQr.BAD_CODE, error.message)
        }
        // The address reason comes first, and a new address drops the code.
        assertEquals(
            CarAddress.NOT_LOCAL,
            assertThrows(IllegalArgumentException::class.java) { PairingDraft("8.8.8.8", "K7 Q2").car() }.message,
        )
        assertNull(draft.typed("192.168.1.6").code)
    }
}
