package com.stephensookra.pullover

/**
 * What the pairing screen holds. `address` is the text in the field, and it is the only address
 * Start drive uses. A scan never changes it: the scanned address waits in `proposedAddress`
 * until the person presses Use this address. `code` is the pairing code for the address in
 * use: scanned with it, or typed from the car screen. Only settings requests need it.
 *
 * The draft has no saved form on purpose. The code is a secret, so the draft lives in memory
 * (PairingModel) and is never put in saved state, which outlives the app's process.
 */
/**
 * A pairing link after it was read: the car it asks for, or the reason it was refused. It is
 * the only form in which a link goes from the link screen to the pairing screen.
 */
class ReadLink private constructor(val asks: PairingQr?, val refused: String?) {
    companion object {
        /** Reads the intent that opened the link screen. Null: not a pairing link (see PairingQr.opened). */
        fun read(action: String?, data: String?, flags: Int = 0): ReadLink? = try {
            PairingQr.opened(action, data, flags)?.let { ReadLink(it, null) }
        } catch (error: IllegalArgumentException) {
            ReadLink(null, error.message)
        }
    }
}

/**
 * Where a read link waits for the pairing screen: in the app's memory and nowhere else. The link
 * carries the pairing code, so it is never put in an intent, which Android can keep on disk with
 * the Recents entry. The pairing screen takes the link once.
 */
class LinkHandOff {
    private var waiting: ReadLink? = null

    @Synchronized fun put(link: ReadLink) {
        waiting = link
    }

    @Synchronized fun take(): ReadLink? = waiting.also { waiting = null }
}

/** What a link that opened the app did to the draft, and the reason to show when it was refused. */
data class OpenedLink(val draft: PairingDraft, val refused: String? = null)

/** One question from a scan or a link: the address and code it asks for, and where it came from. */
data class Proposal(val address: String, val code: String?, val byLink: Boolean)

data class PairingDraft(
    val address: String = "",
    val code: String? = null,
    val proposedAddress: String? = null,
    val proposedCode: String? = null,
    /** The waiting proposal came from a link that opened the app, not from the app's own scanner. */
    val proposedByLink: Boolean = false,
) {
    /**
     * The person typed in the address field. A code belongs to one car, so a new address drops
     * it. A waiting scan keeps waiting.
     */
    fun typed(text: String) = copy(address = text, code = null)

    /** The person typed in the code field. */
    fun coded(text: String) = copy(code = text.ifEmpty { null })

    /** What the scanned QR or the opened link asks for, in words. Null when nothing waits. */
    val proposal: String?
        get() = proposedAddress?.let { address ->
            val code = proposedCode?.let { "with the code $it" } ?: "with no code, so settings stay locked"
            "${if (proposedByLink) "The link" else "The QR"} asks for $address, $code. It is not in use. Check it on the dash."
        }

    /** The heading over the question, and the button that says no. */
    val proposalHeading get() = if (proposedByLink) "Address from a link" else "Scanned address"
    val ignoreLabel get() = if (proposedByLink) "Ignore the link" else "Ignore the scan"

    /** A QR was read. Nothing is in use yet. A second scan replaces the first. */
    fun scanned(qr: PairingQr) =
        copy(proposedAddress = qr.address.url, proposedCode = qr.code, proposedByLink = false)

    /** The question that waits, as the screen shows it. Null when nothing waits. */
    val asked get() = proposedAddress?.let { Proposal(it, proposedCode, proposedByLink) }

    /**
     * The person pressed Use this address. [shown] is the question that button was drawn with.
     * A link can replace the question before the screen is drawn again, so the press counts only
     * when the question that waits now is the one the person saw. Otherwise nothing changes.
     */
    fun accepted(shown: Proposal?) =
        if (shown == null || shown != asked) this else PairingDraft(shown.address, shown.code)

    /** The person pressed Ignore the scan. */
    fun ignored() = copy(proposedAddress = null, proposedCode = null, proposedByLink = false)

    /**
     * The check behind Start drive. Returns the car to read, or throws with the reason to show:
     * a refused address, or a typed code no car could have made.
     */
    fun car(): CarAddress {
        val car = CarAddress.parse(address)
        if (code != null && !PairingQr.isCode(code)) throw IllegalArgumentException(PairingQr.BAD_CODE)
        return car
    }

    /**
     * A link opened the app (see ReadLink.read). A pairing link is treated as a scan: its
     * address waits as a proposal until the person presses Use this address. A link the app
     * can not read changes nothing and comes back with the reason.
     */
    fun opened(link: ReadLink): OpenedLink =
        link.asks?.let { OpenedLink(scanned(it).copy(proposedByLink = true)) } ?: OpenedLink(this, link.refused)

    /** Reads the intent of a link and applies it in one step. Null: not a pairing link. */
    fun opened(action: String?, data: String?, flags: Int = 0): OpenedLink? =
        ReadLink.read(action, data, flags)?.let(::opened)

    /** Start drive checked the field. Show the address the way the car link will use it. */
    fun checked(car: CarAddress) = copy(address = car.url)
}
