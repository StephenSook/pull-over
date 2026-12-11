package com.stephensookra.pullover

/**
 * What the pairing screen holds. `address` is the text in the field, and it is the only address
 * Start drive uses. A scan never changes it: the scanned address waits in `proposedAddress`
 * until the person presses Use this address. `code` is the pairing code for the address in
 * use: scanned with it, or typed from the car screen. Only settings requests need it.
 */
data class PairingDraft(
    val address: String = "",
    val code: String? = null,
    val proposedAddress: String? = null,
    val proposedCode: String? = null,
) {
    /**
     * The person typed in the address field. A code belongs to one car, so a new address drops
     * it. A waiting scan keeps waiting.
     */
    fun typed(text: String) = copy(address = text, code = null)

    /** The person typed in the code field. */
    fun coded(text: String) = copy(code = text.ifEmpty { null })

    /** What the scanned QR asks for, in words. Null when no scan waits. */
    val proposal: String?
        get() = proposedAddress?.let { address ->
            val code = proposedCode?.let { "with the code $it" } ?: "with no code, so settings stay locked"
            "The QR asks for $address, $code. It is not in use. Check it on the dash."
        }

    /** A QR was read. Nothing is in use yet. A second scan replaces the first. */
    fun scanned(qr: PairingQr) = copy(proposedAddress = qr.address.url, proposedCode = qr.code)

    /** The person pressed Use this address. */
    fun accepted() = if (proposedAddress == null) this else PairingDraft(proposedAddress, proposedCode)

    /** The person pressed Ignore the scan. */
    fun ignored() = copy(proposedAddress = null, proposedCode = null)

    /**
     * The check behind Start drive. Returns the car to read, or throws with the reason to show:
     * a refused address, or a typed code no car could have made.
     */
    fun car(): CarAddress {
        val car = CarAddress.parse(address)
        if (code != null && !PairingQr.isCode(code)) throw IllegalArgumentException(PairingQr.BAD_CODE)
        return car
    }

    /** Start drive checked the field. Show the address the way the car link will use it. */
    fun checked(car: CarAddress) = copy(address = car.url)

    fun toList(): List<String?> = listOf(address, code, proposedAddress, proposedCode)

    companion object {
        fun fromList(saved: List<String?>) = PairingDraft(saved[0].orEmpty(), saved[1], saved[2], saved[3])
    }
}
