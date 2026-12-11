package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PairingTest {
    private val qr = PairingQr.parse("http://192.168.1.20:8090?code=A13B")

    @Test fun aScanNeverChangesTheAddressInTheField() {
        val before = PairingDraft("http://10.0.0.5:8080", code = "ZZ9")
        val after = before.scanned(qr)
        assertEquals("http://10.0.0.5:8080", after.address)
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
        val accepted = PairingDraft("http://10.0.0.5:8080").scanned(qr).accepted()
        assertEquals(PairingDraft("http://192.168.1.20:8090", "A13B"), accepted)
        // Nothing waits: accepting again changes nothing.
        assertEquals(accepted, accepted.accepted())
    }

    @Test fun ignoringTheScanKeepsTheAddressAndDropsTheProposal() {
        val before = PairingDraft("http://10.0.0.5:8080", code = "ZZ9")
        assertEquals(before, before.scanned(qr).ignored())
    }

    @Test fun typingKeepsAWaitingScanWaitingAndDropsTheOldDashCode() {
        val typed = PairingDraft("http://10.0.0.5:8080", code = "ZZ9").scanned(qr).typed("http://10.0.0.6:8080")
        assertEquals("http://10.0.0.6:8080", typed.address)
        assertNull(typed.code)
        assertEquals("http://192.168.1.20:8090", typed.proposedAddress)
        assertEquals("A13B", typed.proposedCode)
    }

    @Test fun aSecondScanReplacesTheFirstAndStillChangesNothing() {
        val second = PairingQr.parse("http://dash.local:8090 B77")
        val after = PairingDraft("http://10.0.0.5:8080").scanned(qr).scanned(second)
        assertEquals("http://10.0.0.5:8080", after.address)
        assertEquals("http://dash.local:8090", after.proposedAddress)
        assertEquals("B77", after.proposedCode)
    }

    @Test fun survivesASaveAndRestoreWithTheProposalStillWaiting() {
        val draft = PairingDraft("http://10.0.0.5:8080", "ZZ9").scanned(qr)
        assertEquals(draft, PairingDraft.fromList(draft.toList()))
        assertEquals(PairingDraft(), PairingDraft.fromList(PairingDraft().toList()))
    }

    @Test fun checkingTheFieldShowsTheAddressTheLinkWillUse() {
        val draft = PairingDraft(" 192.168.1.5 ").scanned(qr)
        val checked = draft.checked(CarAddress.parse(draft.address))
        assertEquals("http://192.168.1.5:8080", checked.address)
        assertEquals("http://192.168.1.20:8090", checked.proposedAddress)
    }
}
