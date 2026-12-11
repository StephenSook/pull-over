package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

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
        val accepted = PairingDraft("http://10.0.0.5:8090").scanned(qr).let { it.accepted(it.asked) }
        assertEquals(PairingDraft("http://192.168.1.20:8090", "A13B"), accepted)
        // Nothing waits: accepting again changes nothing.
        assertEquals(accepted, accepted.accepted(accepted.asked))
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

    @Test fun readsAPairingLinkFromTheIntentThatOpenedTheApp() {
        val link = "pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090&code=A13B"
        fun PairingQr?.asked() = this?.let { it.address.url to it.code }
        assertEquals("http://192.168.1.20:8090" to "A13B", PairingQr.opened(PairingQr.VIEW, link).asked())
        assertEquals(
            qr.asked(),
            PairingQr.opened(PairingQr.VIEW, "pullover://pair?code=A13B&url=http%3A%2F%2F192.168.1.20%3A8090").asked(),
        )
        // Not a fresh view of a pullover link: the app opens as usual.
        assertNull(PairingQr.opened("android.intent.action.MAIN", link))
        assertNull(PairingQr.opened(null, link))
        assertNull(PairingQr.opened(PairingQr.VIEW, null))
        assertNull(PairingQr.opened(PairingQr.VIEW, link, flags = PairingQr.FROM_HISTORY or 0x10000000))
        // Only the pairing link is read from outside the app, never a bare web address.
        assertNull(PairingQr.opened(PairingQr.VIEW, "http://192.168.1.20:8090/?pair=A13B"))
        // A link the app can not use is refused with the reason, by the same rules as a scan.
        val refused = mapOf(
            "pullover://pair?url=http%3A%2F%2F8.8.8.8%3A8090&code=A13B" to CarAddress.NOT_LOCAL,
            "pullover://pair?url=https%3A%2F%2F192.168.1.20%3A8090&code=A13B" to CarAddress.NO_HTTPS,
            "pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090" to PairingQr.BAD_CODE,
            "pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090&code=bad%20code" to PairingQr.BAD_CODE,
            "pullover://pair?url=192.168.1.20&code=A13B" to PairingQr.NOT_A_PAIRING_LINK,
            "pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090&code=A13B&start=1" to PairingQr.NOT_A_PAIRING_LINK,
            "pullover://start?url=http%3A%2F%2F192.168.1.20%3A8090&code=A13B" to PairingQr.NOT_A_PAIRING_LINK,
            "pullover://pair" to PairingQr.NOT_A_PAIRING_LINK,
            "pullover:pair?url=x" to PairingQr.NOT_A_PAIRING_LINK,
        )
        for ((bad, reason) in refused) {
            val error = assertThrows(bad, IllegalArgumentException::class.java) { PairingQr.opened(PairingQr.VIEW, bad) }
            assertEquals(bad, reason, error.message)
        }
    }

    @Test fun aPairingLinkIsAProposalAndNeverPairsByItself() {
        val link = "pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090&code=A13B"
        val before = PairingDraft("http://10.0.0.5:8090", code = "ZZ9")
        val opened = before.opened(PairingQr.VIEW, link)
        // The same as a scan: the address and code in use do not change. The link waits for a yes.
        assertEquals(OpenedLink(before.scanned(qr).copy(proposedByLink = true)), opened)
        val after = checkNotNull(opened).draft
        assertEquals(listOf("http://10.0.0.5:8090", "ZZ9"), listOf(after.address, after.code))
        assertEquals("http://10.0.0.5:8090", after.car().url)
        assertEquals(
            "The link asks for http://192.168.1.20:8090, with the code A13B. It is not in use. Check it on the dash.",
            after.proposal,
        )
        assertEquals("Address from a link" to "Ignore the link", after.proposalHeading to after.ignoreLabel)
        // A scan after it replaces it, and the words go back to the scan's.
        assertEquals("Scanned address" to "Ignore the scan", after.scanned(qr).let { it.proposalHeading to it.ignoreLabel })
        assertEquals(PairingDraft("http://192.168.1.20:8090", "A13B"), after.accepted(after.asked))
        assertEquals(before, after.ignored())
        // With no address yet, the field stays empty and Start drive has nothing to start.
        val empty = checkNotNull(PairingDraft().opened(PairingQr.VIEW, link)).draft
        assertEquals("", empty.address)
        assertThrows(IllegalArgumentException::class.java) { empty.car() }

        // A link the app can not read changes nothing and says why.
        val waiting = before.scanned(qr)
        assertEquals(
            OpenedLink(waiting, CarAddress.NOT_LOCAL),
            waiting.opened(PairingQr.VIEW, "pullover://pair?url=http%3A%2F%2F8.8.8.8&code=A13B"),
        )
        // Any other way of opening the app is not a link at all.
        assertNull(before.opened("android.intent.action.MAIN", null))
        assertNull(before.opened(PairingQr.VIEW, link, flags = PairingQr.FROM_HISTORY))
    }

    @Test fun aReadLinkWaitsInMemoryAndIsTakenOnce() {
        val link = "pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090&code=A13B"
        val read = checkNotNull(ReadLink.read(PairingQr.VIEW, link))
        assertEquals("http://192.168.1.20:8090" to "A13B", read.asks?.let { it.address.url to it.code })
        assertNull(read.refused)
        // A link the app can not use is handed on with its reason and with nothing to ask.
        val bad = checkNotNull(ReadLink.read(PairingQr.VIEW, "pullover://pair?url=http%3A%2F%2F8.8.8.8&code=A13B"))
        assertEquals(null to CarAddress.NOT_LOCAL, bad.asks to bad.refused)
        // Not a view of a pairing link: nothing to hand on.
        assertNull(ReadLink.read("android.intent.action.MAIN", link))
        assertNull(ReadLink.read(PairingQr.VIEW, "https://example.com/?code=A13B"))

        val handOff = LinkHandOff()
        assertNull(handOff.take())
        handOff.put(bad)
        handOff.put(read)                      // a second link before the screen came up: the last one waits
        val model = PairingModel()
        model.draft = PairingDraft("http://10.0.0.5:8090", "ZZ9")
        handOff.take()?.let(model::open)
        assertNull(handOff.take())             // taken once: a screen made again does not ask twice
        // The same result as a scan: the address in use stays, and the question waits for a tap.
        assertEquals(PairingDraft("http://10.0.0.5:8090", "ZZ9").scanned(qr).copy(proposedByLink = true), model.draft)
        assertEquals(OpenedLink(model.draft), model.opened)
        model.open(bad)
        assertEquals(CarAddress.NOT_LOCAL, model.opened?.refused)
    }

    @Test fun aPairingLinkNeverBecomesTheIntentOfATaskInRecents() {
        // Android keeps a task's first intent, with its full link, in the Recents data on disk. The
        // link holds the pairing code. So a link goes to its own small screen that is in no Recents
        // entry, is never saved, and closes at once. The main screen takes no link at all.
        val manifest = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(File("src/main/AndroidManifest.xml"))
        val activities = manifest.getElementsByTagName("activity").let { list ->
            (0 until list.length).map { list.item(it) as Element }
        }
        assertTrue("activities found: ${activities.size}", activities.size >= 3)
        fun Element.data() = getElementsByTagName("data").let { list -> (0 until list.length).map { list.item(it) as Element } }
        val linked = activities.filter { it.data().isNotEmpty() }
        assertEquals(listOf(".PairLinkActivity"), linked.map { it.getAttribute("android:name") })
        val link = linked.single()
        assertEquals(listOf("pullover" to "pair"), link.data().map { it.getAttribute("android:scheme") to it.getAttribute("android:host") })
        assertEquals(
            mapOf(
                "android:exported" to "true",
                "android:excludeFromRecents" to "true",
                "android:autoRemoveFromRecents" to "true",
                "android:noHistory" to "true",
                "android:persistableMode" to "persistNever",
                "android:taskAffinity" to "",
                "android:theme" to "@android:style/Theme.NoDisplay",
            ),
            listOf(
                "android:exported", "android:excludeFromRecents", "android:autoRemoveFromRecents", "android:noHistory",
                "android:persistableMode", "android:taskAffinity", "android:theme",
            ).associateWith { if (link.hasAttribute(it)) link.getAttribute(it) else "(not set)" },
        )
        // The link screen hands on what it read in memory. The intent it sends carries no link and no extra.
        val source = File("src/main/java/com/stephensookra/pullover/PairLinkActivity.kt").readText()
        assertTrue("links.put(" in source && "finish()" in source)
        assertEquals(
            emptyList<String>(),
            Regex("putExtra|setData|\\.data\\s*=|Intent\\(intent\\)|fillIn|setIntent").findAll(source).map { it.value }.toList(),
        )
        // The main screen reads no link from any intent.
        val main = File("src/main/java/com/stephensookra/pullover/MainActivity.kt").readText()
        assertTrue("links.take()" in main)
        assertEquals(emptyList<String>(), Regex("dataString|intent\\??\\.data\\b|getData\\(").findAll(main).map { it.value }.toList())
    }

    @Test fun useThisAddressAcceptsOnlyTheQuestionThatWasOnScreen() {
        fun link(host: String, code: String) = "pullover://pair?url=http%3A%2F%2F$host%3A8090&code=$code"
        val before = PairingDraft("http://10.0.0.9:8090", "ZZ9")
        val first = checkNotNull(before.opened(PairingQr.VIEW, link("10.0.0.5", "AB12"))).draft
        val shown = first.asked
        assertEquals(Proposal("http://10.0.0.5:8090", "AB12", byLink = true), shown)
        // A second link comes in while the first question is still on screen.
        val second = checkNotNull(first.opened(PairingQr.VIEW, link("192.168.1.20", "CD34"))).draft
        // The button was drawn with the first question. The tap does not accept the second: nothing
        // changes, and the second question stays for the person to read.
        assertEquals(second, second.accepted(shown))
        assertEquals("http://10.0.0.9:8090" to "ZZ9", second.address to second.code)
        // A tap on the button drawn with the second question accepts it.
        assertEquals(PairingDraft("http://192.168.1.20:8090", "CD34"), second.accepted(second.asked))
        // The same address with another code, or from a scan and not a link, is another question.
        assertEquals(second, second.accepted(Proposal("http://192.168.1.20:8090", "AB12", byLink = true)))
        assertEquals(second, second.accepted(Proposal("http://192.168.1.20:8090", "CD34", byLink = false)))
        // A button with no question, or a tap after the question went away, accepts nothing.
        assertEquals(second, second.accepted(null))
        assertEquals(before, before.accepted(shown))
    }

    @Test fun aStartThatWaitsForThePermissionAnswerStartsTheAddressThatWasTapped() {
        fun StartRequest?.asked() = this?.let { it.car.url to it.code }
        val model = PairingModel()
        model.draft = PairingDraft("http://192.168.1.20:8090", "A13B")
        model.holdStart(model.draft.car(), model.draft.code)
        // The field changes while Android's permission question is up. The tap was for the first address.
        model.draft = PairingDraft("http://10.0.0.5:8090")
        assertEquals("http://192.168.1.20:8090" to "A13B", model.takeStart().asked())
        // One tap starts one drive.
        assertNull(model.takeStart())

        // The process died while the question was up. The new screen holds the address from the last
        // drive, not the one that was tapped, so the answer starts nothing: the person taps Start drive again.
        val reborn = PairingModel()
        reborn.draft = PairingDraft("http://10.0.0.5:8090")
        assertNull(reborn.takeStart())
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
        assertEquals(PairingDraft("http://192.168.1.20:8090", null), waiting.accepted(waiting.asked))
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
