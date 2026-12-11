package com.stephensookra.pullover

/**
 * What the pairing screen holds. `address` is the text in the field, and it is the only address
 * Start drive uses. A scan never changes it: the scanned address waits in `proposedAddress`
 * until the person presses Use this address. `code` is the dash code that came with the
 * address in use.
 */
data class PairingDraft(
    val address: String = "",
    val code: String? = null,
    val proposedAddress: String? = null,
    val proposedCode: String? = null,
) {
    /** The person typed in the field. A typed address has no dash code. A waiting scan keeps waiting. */
    fun typed(text: String) = copy(address = text, code = null)

    /** A QR was read. Nothing is in use yet. A second scan replaces the first. */
    fun scanned(qr: PairingQr) = copy(proposedAddress = qr.address.url, proposedCode = qr.code)

    /** The person pressed Use this address. */
    fun accepted() = if (proposedAddress == null) this else PairingDraft(proposedAddress, proposedCode)

    /** The person pressed Ignore the scan. */
    fun ignored() = copy(proposedAddress = null, proposedCode = null)

    /** Start drive checked the field. Show the address the way the car link will use it. */
    fun checked(car: CarAddress) = copy(address = car.url)

    fun toList(): List<String?> = listOf(address, code, proposedAddress, proposedCode)

    companion object {
        fun fromList(saved: List<String?>) = PairingDraft(saved[0].orEmpty(), saved[1], saved[2], saved[3])
    }
}
