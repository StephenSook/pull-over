package com.stephensookra.pullover

import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.Dns
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okio.BufferedSource
import okio.ByteString
import java.io.EOFException
import java.io.IOException
import java.net.Inet6Address
import java.net.InetAddress
import java.net.Proxy
import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder
import java.net.UnknownHostException
import java.util.Locale
import java.util.concurrent.TimeUnit

private const val BRIDGE_DOMAIN = "pullover-bridge.invalid"

// A protocol v1 state object is under 1 KiB. These caps stop a broken or hostile
// bridge from filling memory with one endless line or one endless event.
internal const val MAX_SSE_LINE_BYTES = 16L * 1024
internal const val MAX_SSE_EVENT_BYTES = 64L * 1024

// A settings reply is one small object: accepted, and a short reason. The phone reads this
// much and no more, so an endless reply ends as a settings error instead of filling memory.
internal const val MAX_SETTINGS_REPLY_BYTES = 4L * 1024

class CarAddress private constructor(val host: String, val port: Int) {
    private val hostLiteral = if (':' in host) "[$host]" else host
    val authority = "$hostLiteral:$port"
    val url = "http://$authority"

    fun addresses(): List<InetAddress> {
        val candidates = InetAddress.getAllByName(host)
        val local = candidates.filter(::isLocal)
        if (local.isEmpty() || local.size != candidates.size) {
            throw UnknownHostException("The car address must resolve only to local IPs")
        }
        return local
    }

    companion object {
        /** The port of the car bridge as this prototype is run: QEMU forwards it to the host. */
        const val DEFAULT_PORT = 8090
        const val EXAMPLE = "http://192.168.1.10:$DEFAULT_PORT"
        const val FORMAT = "Enter the car address, such as $EXAMPLE."
        const val HTTP_ONLY = "The car address must start with http://."
        const val NO_HTTPS = "The car bridge does not use https. Start the car address with http://."
        const val NOT_LOCAL = "Only local and private network addresses are accepted. " +
            "Use the car's IP on this network, or its .local name."

        /**
         * Accepts only plain HTTP to a car on this network: localhost, a private or link-local
         * IP literal, or a .local name. Everything else is refused with one of the
         * messages above, so a typed or scanned address can never point the phone at the internet.
         */
        fun parse(input: String): CarAddress {
            val value = input.trim()
            val uri = try {
                URI(if ("://" in value) value else "http://$value")
            } catch (_: URISyntaxException) {
                throw IllegalArgumentException(FORMAT)
            }
            val scheme = uri.scheme?.lowercase(Locale.ROOT)
            if (scheme == "https") throw IllegalArgumentException(NO_HTTPS)
            if (scheme != "http") throw IllegalArgumentException(HTTP_ONLY)
            val authority = uri.rawAuthority
            val plain = !authority.isNullOrEmpty() && '@' !in authority && uri.rawQuery == null &&
                uri.rawFragment == null && (uri.rawPath.isNullOrEmpty() || uri.rawPath == "/")
            if (!plain) throw IllegalArgumentException(FORMAT)
            // Not a name a host can have, such as "127.1" or "car..local". No local address is spelled so.
            val host = uri.host?.removeSurrounding("[", "]")?.lowercase(Locale.ROOT)
                ?: throw IllegalArgumentException(NOT_LOCAL)
            val port = if (uri.port == -1) DEFAULT_PORT else uri.port
            if (port !in 1..65535) throw IllegalArgumentException(FORMAT)
            val local = when {
                host == "localhost" -> true
                ':' in host -> {
                    // A zone id such as %wlan0 names an interface on one device. It is not an address.
                    if ('%' in host) throw IllegalArgumentException(FORMAT)
                    // An IPv4 address written inside an IPv6 one (::ffff:127.0.0.1) is refused, not unwrapped.
                    literal(host).let { it is Inet6Address && isLocal(it) }
                }
                host.endsWith(".local") -> true
                host.all { it.isDigit() || it == '.' } -> {
                    // Four plain decimal parts. A leading zero can be read as octal, so "010.0.0.1"
                    // could mean 10.0.0.1 or 8.0.0.1. It is refused, not guessed.
                    val parts = host.split('.')
                    val decimal = parts.all { it.toIntOrNull() in 0..255 && (it.length == 1 || !it.startsWith('0')) }
                    parts.size == 4 && decimal && isLocal(literal(host))
                }
                else -> false
            }
            if (!local) throw IllegalArgumentException(NOT_LOCAL)
            return CarAddress(host, port)
        }

        /** An IP literal only: these hosts never reach DNS. */
        private fun literal(host: String): InetAddress = try {
            InetAddress.getByName(host)
        } catch (_: UnknownHostException) {
            throw IllegalArgumentException(FORMAT)
        }
    }
}

/**
 * The car network: loopback, the private IPv4 ranges 10/8, 172.16/12 and 192.168/16, IPv4
 * link-local 169.254/16, IPv6 unique local fd00::/8 and IPv6 link-local fe80::/10. Nothing else.
 */
internal fun isLocal(address: InetAddress): Boolean {
    val bytes = address.address
    fun at(index: Int) = bytes[index].toInt() and 0xff
    return when (bytes.size) {
        4 -> at(0) == 127 || at(0) == 10 || (at(0) == 172 && at(1) in 16..31) ||
            (at(0) == 192 && at(1) == 168) || (at(0) == 169 && at(1) == 254)
        16 -> address.isLoopbackAddress || at(0) == 0xfd || (at(0) == 0xfe && (at(1) and 0xc0) == 0x80)
        else -> false
    }
}

/**
 * What a dash QR or a pairing link holds: the car address, and the settings code when it has one.
 * Reading the state needs no code. Three forms are accepted and nothing else:
 *
 *     http://host:port
 *     http://host:port/?pair=CODE
 *     pullover://pair?url=<percent-encoded http://host:port>&code=CODE
 *
 * The address passes the same rule as a typed one (CarAddress.parse).
 */
data class PairingQr(val address: CarAddress, val code: String?) {
    companion object {
        const val NOT_A_CAR = "This QR is not a car address."
        const val BAD_CODE = "A pairing code has 1 to 32 letters, digits or hyphens."
        const val NOT_A_PAIRING_LINK = "This link is not a Pull Over pairing link."
        const val VIEW = "android.intent.action.VIEW"

        /** Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY: the app was reopened from the recent apps list. */
        const val FROM_HISTORY = 0x00100000
        private val codeForm = Regex("[A-Za-z0-9-]{1,32}")

        fun isCode(text: String) = codeForm.matches(text)

        fun parse(raw: String): PairingQr {
            val text = raw.trim()
            if (text.startsWith("pullover:", ignoreCase = true)) return link(text)
            // A QR spells its scheme out. Bare words are not read as a host name.
            if ("://" !in text) throw IllegalArgumentException(NOT_A_CAR)
            val mark = text.indexOf('?')
            if (mark == -1) return PairingQr(CarAddress.parse(text), null)
            val query = text.substring(mark + 1)
            if (!query.startsWith("pair=")) throw IllegalArgumentException(NOT_A_CAR)
            return PairingQr(CarAddress.parse(text.substring(0, mark)), code(query.removePrefix("pair=")))
        }

        /**
         * What a link that opened the app asks for. [action], [data] and [flags] are the
         * intent's. Null when the intent is not a fresh view of a `pullover:` link: the app
         * then opens as usual. Throws with the reason when the link is not one the app reads.
         * The result is a proposal, like a scan. Nothing here puts an address in use.
         */
        fun opened(action: String?, data: String?, flags: Int = 0): PairingQr? {
            if (action != VIEW || data == null || flags and FROM_HISTORY != 0) return null
            val text = data.trim()
            // Only the pairing link is read from outside the app, never a bare web address.
            if (!text.startsWith("pullover:", ignoreCase = true)) return null
            return try {
                link(text)
            } catch (error: IllegalArgumentException) {
                throw if (error.message == NOT_A_CAR) IllegalArgumentException(NOT_A_PAIRING_LINK) else error
            }
        }

        private fun link(text: String): PairingQr {
            val uri = try {
                URI(text)
            } catch (_: URISyntaxException) {
                throw IllegalArgumentException(NOT_A_CAR)
            }
            val plain = uri.rawAuthority == "pair" && uri.rawPath.isNullOrEmpty() && uri.rawFragment == null
            val fields = uri.rawQuery?.split('&')?.map { it.substringBefore('=') to it.substringAfter('=', "") }
            if (!plain || fields == null) throw IllegalArgumentException(NOT_A_CAR)
            // Exactly one url and one code, in either order. A link is for pairing, so it must carry a code.
            val names = fields.map { it.first }.sorted()
            if (names == listOf("url")) throw IllegalArgumentException(BAD_CODE)
            if (names != listOf("code", "url")) throw IllegalArgumentException(NOT_A_CAR)
            val url = try {
                URLDecoder.decode(fields.first { it.first == "url" }.second, "UTF-8")
            } catch (_: IllegalArgumentException) {
                throw IllegalArgumentException(NOT_A_CAR)
            }
            if ("://" !in url) throw IllegalArgumentException(NOT_A_CAR)
            return PairingQr(CarAddress.parse(url), code(fields.first { it.first == "code" }.second))
        }

        private fun code(text: String) = text.takeIf(::isCode) ?: throw IllegalArgumentException(BAD_CODE)
    }
}

/** The car answered a settings request with a refusal of the pairing code, not of the request. */
class SettingsDenied(message: String) : IOException(message)

internal const val SETTINGS_REPLY_TOO_LARGE = "The settings reply was too large."

/** The wait before the one retry of a settings request that the car answered with 429. */
internal const val BUSY_RETRY_MS = 1_000L

/** The car answered a settings request with 429: it takes none for a moment. */
private class CarBusy : IOException("The car answered 429")

sealed interface StreamSignal {
    /** The car answered 200 with an event stream. Nothing has been read from it yet. */
    data object Opened : StreamSignal
    data class State(val frame: StateFrame) : StreamSignal
    data object Heartbeat : StreamSignal
    data object Error : StreamSignal
}

/**
 * The link to one car. `code` is the pairing code from the car screen. It rides only on
 * POST /settings, as `Authorization: Bearer <code>`. GET /state never carries it.
 */
class CarClient(private val address: CarAddress, private val code: String? = null) {
    /** Settings requests need the code. Reading the state does not. */
    val paired get() = code != null

    private val client = OkHttpClient.Builder()
        .proxy(Proxy.NO_PROXY)
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
        // The library sends a request again by itself after a 503 with "Retry-After: 0", whatever
        // the setting above says. Take the header away so every answer comes back as it is: the
        // link shows the fault and waits its own backoff, and a settings request is sent once.
        .addNetworkInterceptor { chain ->
            val answer = chain.proceed(chain.request())
            if (answer.header("Retry-After") == null) answer else answer.newBuilder().removeHeader("Retry-After").build()
        }
        .dns(object : Dns {
            override fun lookup(hostname: String): List<InetAddress> {
                if (hostname != BRIDGE_DOMAIN) throw UnknownHostException(hostname)
                return address.addresses()
            }
        })
        .connectTimeout(3, TimeUnit.SECONDS)
        .readTimeout(3, TimeUnit.SECONDS)
        .build()

    private fun request(path: String): Request.Builder =
        Request.Builder().url("http://$BRIDGE_DOMAIN:${address.port}$path")
            .header("Host", address.authority)

    /**
     * Reads one state stream into [link]. [seen] gives each signal to the link. The read ends
     * when the car ends the stream, and as soon as the link refuses it: after LINK ERROR,
     * from bad data or from a frame the sequence rule refuses, the client closes the stream
     * itself, so the next connection can bring the first valid frame.
     */
    suspend fun follow(link: StateLink, seen: suspend (StreamSignal) -> Unit) = stream { signal ->
        seen(signal)
        !link.refusesStream
    }

    /** Reads one state stream. [signal] answers whether to keep reading. */
    suspend fun stream(signal: suspend (StreamSignal) -> Boolean) {
        val call = client.newCall(request("/state").header("Accept", "text/event-stream").build())
        useCall(call) {
            call.execute().use { response ->
                if (!response.isStateStream()) {
                    signal(StreamSignal.Error)
                    return@use
                }
                if (!signal(StreamSignal.Opened)) return@use
                readEvents(response.body!!.source(), signal)
            }
        }
    }

    /**
     * Asks the car to change the side. The car can answer 429 for up to a second after wrong
     * codes from any device, even to the right code. Then the request is sent once more after
     * [BUSY_RETRY_MS], and a second 429 ends it with [Presenter.CAR_BUSY]. No other answer is
     * asked again: a refused code (401) or a car with no code (403) would only be refused again.
     * [pause] waits before the one retry.
     */
    suspend fun settings(side: Side, pause: suspend (Long) -> Unit = { delay(it) }): SettingsReply =
        try {
            settingsOnce(side)
        } catch (_: CarBusy) {
            pause(BUSY_RETRY_MS)
            try {
                settingsOnce(side)
            } catch (_: CarBusy) {
                throw SettingsDenied(Presenter.CAR_BUSY)
            }
        }

    private suspend fun settingsOnce(side: Side): SettingsReply {
        val body = """{"v":1,"side":"${side.name}"}""".toRequestBody("application/json".toMediaType())
        val http = client.newBuilder().callTimeout(5, TimeUnit.SECONDS).build()
        // No code, no request: the car would refuse it, and a refusal there is not an answer.
        val token = code ?: throw SettingsDenied(Presenter.SETTINGS_NEED_CODE)
        val call = http.newCall(request("/settings").header("Authorization", "Bearer $token").post(body).build())
        return useCall(call) {
            call.execute().use { response ->
                when (response.code) {
                    202 -> Unit
                    401 -> throw SettingsDenied(Presenter.CODE_NOT_ACCEPTED)
                    403 -> throw SettingsDenied(Presenter.NO_CODE_ON_CAR)
                    429 -> throw CarBusy()
                    else -> throw ProtocolError("QNX returned HTTP ${response.code}")
                }
                val source = response.body?.source() ?: throw ProtocolError("Empty settings reply")
                // request() buffers at most one byte past the cap. True means the reply is longer.
                if (source.request(MAX_SETTINGS_REPLY_BYTES + 1)) throw ProtocolError(SETTINGS_REPLY_TOO_LARGE)
                Protocol.settings(source.readUtf8())
            }
        }
    }

    private suspend fun <T> useCall(call: Call, read: suspend () -> T): T = coroutineScope {
        val cancelCall = launch(start = CoroutineStart.UNDISPATCHED) {
            try {
                awaitCancellation()
            } finally {
                call.cancel()
            }
        }
        try {
            withContext(Dispatchers.IO) { read() }
        } finally {
            cancelCall.cancel()
        }
    }
}

/**
 * The only answer that opens a state stream: HTTP 200 with the event stream content type, as the
 * answer to the one request the client sent. An answer that follows an earlier answer means the
 * library retried or followed by itself, so it is a fault whatever it holds.
 */
internal fun Response.isStateStream(): Boolean {
    val type = body?.contentType()
    return code == 200 && priorResponse == null && type?.type == "text" && type.subtype == "event-stream"
}

private class LineTooLong : IOException("An event stream line is over the limit")

private const val CR = '\r'.code.toByte()
private const val LF = '\n'.code.toByte()
private val LINE_ENDS = ByteString.of(CR, LF)

/**
 * Reads an event stream line by line. A line ends with CR, LF or CRLF, as the event stream
 * format says, so a car that ends lines with a lone CR is read the same way.
 *
 * A CR at the very end of what has arrived may be the first half of CRLF. The line is given at
 * once all the same, and an LF that comes next is dropped as part of that line end. So a state
 * that ends with a lone CR shows when it arrives, not one heartbeat later.
 */
private class EventLines(private val source: BufferedSource) {
    private var afterCr = false

    /**
     * The bytes of the line the last call to [next] gave: the line and its line end, so CRLF
     * counts as two. When the line ended with a CR at the very end of what had arrived, the CR
     * counts as one here, and an LF that comes after it shows up in [lateLf] or [closeEnd].
     */
    var wireBytes = 0L
        private set

    /**
     * 1 when the last call to [next] first dropped an LF whose CR ended the line before, in an
     * earlier read. That byte belongs to the line before, not to the line just given.
     */
    var lateLf = 0L
        private set

    /**
     * Settles the line end of the line just given, when it ended with a CR at the very end of
     * what had arrived: waits for the next byte and takes it if it is the LF of the pair.
     * Returns the bytes taken, 1 or 0.
     */
    fun closeEnd(): Long {
        if (!afterCr) return 0
        afterCr = false
        if (!source.request(1) || source.buffer[0] != LF) return 0
        source.skip(1)
        return 1
    }

    /** The next line. Null at the end of the stream; a last line with no line end is dropped. */
    fun next(): String? {
        val buffer = source.buffer
        wireBytes = 0
        lateLf = 0
        if (afterCr) {
            afterCr = false
            if (!source.request(1)) return null
            if (buffer[0] == LF) {
                source.skip(1)
                lateLf = 1
            }
        }
        var from = 0L
        while (true) {
            val end = buffer.indexOfElement(LINE_ENDS, from)
            if (end == -1L) {
                if (buffer.size > MAX_SSE_LINE_BYTES) throw LineTooLong()
                from = buffer.size
                if (!source.request(from + 1)) return null
                continue
            }
            if (end > MAX_SSE_LINE_BYTES) throw LineTooLong()
            // An LF that is already here after a CR is taken with it. Only a CR at the very end
            // of what has arrived is remembered, so the line is not held back for a byte.
            val crlf = buffer[end] == CR && buffer.size > end + 1 && buffer[end + 1] == LF
            afterCr = buffer[end] == CR && !crlf
            val line = source.readUtf8(end)
            val ends = if (crlf) 2L else 1L
            source.skip(ends)
            wireBytes += end + ends
            return line
        }
    }
}

internal suspend fun readEvents(source: BufferedSource, signal: suspend (StreamSignal) -> Boolean) {
    var event = ""
    val data = StringBuilder()
    // Bytes on the wire of every event line since the last dispatch, line ends included, the
    // current line too. A comment line is a heartbeat, not part of an event, so it is not counted.
    // The count must not depend on how the stream was cut into reads, so a CRLF is two bytes of
    // the line it ends even when the LF comes in a later read than the CR.
    var eventBytes = 0L
    // The line before was a counted line of the event that is still open.
    var openLine = false
    val lines = EventLines(source)
    try {
        while (true) {
            val line = try {
                lines.next() ?: return
            } catch (_: LineTooLong) {
                // No line end within the line limit: the car is sending more than any state needs.
                signal(StreamSignal.Error)
                return
            }
            // A late LF belongs to the line before. It counts when that line was part of the open
            // event. After a comment or after the blank line of an event already given, it does not.
            if (openLine) eventBytes += lines.lateLf
            if (eventBytes > MAX_SSE_EVENT_BYTES) {
                signal(StreamSignal.Error)
                return
            }
            if (line.startsWith(':')) {
                openLine = false
                if (!signal(StreamSignal.Heartbeat)) return
                continue
            }
            eventBytes += lines.wireBytes
            // The blank line that ends an event can end with a CR whose LF is still on its way.
            // Only at exactly the limit does that one byte decide, so only then wait for it.
            if (line.isEmpty() && eventBytes == MAX_SSE_EVENT_BYTES) eventBytes += lines.closeEnd()
            if (eventBytes > MAX_SSE_EVENT_BYTES) {
                signal(StreamSignal.Error)
                return
            }
            openLine = line.isNotEmpty()
            if (line.isEmpty()) {
                eventBytes = 0
                when {
                    event == "heartbeat" -> if (!signal(StreamSignal.Heartbeat)) return
                    event == "state" || (event.isEmpty() && data.isNotEmpty()) -> {
                        val frame = try {
                            Protocol.state(data.toString())
                        } catch (_: ProtocolError) {
                            null
                        }
                        if (frame == null) {
                            // LINK ERROR holds until this stream is closed, so stop reading it here.
                            signal(StreamSignal.Error)
                            return
                        }
                        if (!signal(StreamSignal.State(frame))) return
                    }
                }
                event = ""
                data.clear()
                continue
            }
            val value = line.substringAfter(':', "").removePrefix(" ")
            when (line.substringBefore(':')) {
                "event" -> event = value
                "data" -> data.appendLine(value)
            }
        }
    } catch (_: EOFException) {
        // A broken connection may end halfway through a line. The watchdog owns its deadline.
    }
}
