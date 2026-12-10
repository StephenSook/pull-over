package com.stephensookra.pullover

import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.Dns
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSource
import java.io.EOFException
import java.io.IOException
import java.net.InetAddress
import java.net.Proxy
import java.net.URI
import java.net.URISyntaxException
import java.net.UnknownHostException
import java.util.Locale
import java.util.concurrent.TimeUnit

private const val BRIDGE_DOMAIN = "pullover-bridge.invalid"
private const val MAX_MESSAGE_BYTES = 64L * 1024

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
        fun parse(input: String): CarAddress {
            try {
                val value = input.trim()
                val uri = URI(if ("://" in value) value else "http://$value")
                val host = uri.host?.removeSurrounding("[", "]")?.lowercase(Locale.ROOT)
                val port = if (uri.port == -1) 8080 else uri.port
                require(
                    uri.scheme.equals("http", ignoreCase = true) && host != null &&
                        uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null &&
                        (uri.rawPath.isNullOrEmpty() || uri.rawPath == "/") && port in 1..65535,
                )
                when {
                    host == "localhost" -> Unit
                    host.endsWith(".local") && ':' !in host -> Unit
                    host.all { it.isDigit() || it == '.' } -> {
                        require(host.split('.').size == 4)
                        require(host.split('.').all { it.toIntOrNull() in 0..255 })
                        require(isLocal(InetAddress.getByName(host)))
                    }
                    ':' in host && '%' !in host -> require(isLocal(InetAddress.getByName(host)))
                    else -> throw IllegalArgumentException()
                }
                return CarAddress(host, port)
            } catch (_: URISyntaxException) {
                throw invalidAddress()
            } catch (_: IllegalArgumentException) {
                throw invalidAddress()
            } catch (_: UnknownHostException) {
                throw invalidAddress()
            }
        }

        private fun invalidAddress() =
            IllegalArgumentException("Enter a local IP or .local name, with the car's HTTP port.")
    }
}

private fun isLocal(address: InetAddress): Boolean {
    val bytes = address.address
    val isUniqueLocalV6 = bytes.size == 16 && (bytes[0].toInt() and 0xfe) == 0xfc
    return address.isLoopbackAddress || address.isSiteLocalAddress ||
        address.isLinkLocalAddress || isUniqueLocalV6
}

data class PairingQr(val address: CarAddress, val code: String) {
    companion object {
        private val payload = Regex("""(http://[^\s?#]+)(?:\?code=|\s+)([A-Za-z0-9-]{1,32})""")

        fun parse(raw: String): PairingQr {
            val match = payload.matchEntire(raw.trim())
                ?: throw IllegalArgumentException("This QR must contain a car address and short code.")
            return PairingQr(CarAddress.parse(match.groupValues[1]), match.groupValues[2])
        }
    }
}

sealed interface StreamSignal {
    data class State(val frame: StateFrame) : StreamSignal
    data object Heartbeat : StreamSignal
    data object Error : StreamSignal
}

class CarClient(private val address: CarAddress) {
    private val client = OkHttpClient.Builder()
        .proxy(Proxy.NO_PROXY)
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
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

    suspend fun stream(signal: suspend (StreamSignal) -> Unit) {
        val call = client.newCall(request("/state").header("Accept", "text/event-stream").build())
        useCall(call) {
            call.execute().use { response ->
                val type = response.body?.contentType()
                if (response.code != 200 || type?.type != "text" || type.subtype != "event-stream") {
                    signal(StreamSignal.Error)
                    return@use
                }
                readEvents(response.body!!.source(), signal)
            }
        }
    }

    suspend fun settings(side: Side): SettingsReply {
        val body = """{"v":1,"side":"${side.name}"}""".toRequestBody("application/json".toMediaType())
        val http = client.newBuilder().callTimeout(5, TimeUnit.SECONDS).build()
        val call = http.newCall(request("/settings").post(body).build())
        return useCall(call) {
            call.execute().use { response ->
                if (response.code != 202) throw ProtocolError("QNX returned HTTP ${response.code}")
                val source = response.body?.source() ?: throw ProtocolError("Empty settings reply")
                if (source.request(MAX_MESSAGE_BYTES + 1)) throw ProtocolError("Settings reply too large")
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

private suspend fun readEvents(source: BufferedSource, signal: suspend (StreamSignal) -> Unit) {
    var event = ""
    val data = StringBuilder()
    try {
        while (!source.exhausted()) {
            val line = source.readUtf8LineStrict(MAX_MESSAGE_BYTES)
            if (line.isEmpty()) {
                when {
                    event == "heartbeat" -> signal(StreamSignal.Heartbeat)
                    event == "state" || (event.isEmpty() && data.isNotEmpty()) -> {
                        val frame = try {
                            Protocol.state(data.toString())
                        } catch (_: ProtocolError) {
                            null
                        }
                        signal(frame?.let(StreamSignal::State) ?: StreamSignal.Error)
                    }
                }
                event = ""
                data.clear()
                continue
            }
            if (line.startsWith(':')) {
                signal(StreamSignal.Heartbeat)
                continue
            }
            val value = line.substringAfter(':', "").removePrefix(" ")
            when (line.substringBefore(':')) {
                "event" -> event = value
                "data" -> {
                    if (data.length + value.length + 1 > MAX_MESSAGE_BYTES) {
                        signal(StreamSignal.Error)
                        return
                    }
                    data.appendLine(value)
                }
            }
        }
    } catch (_: EOFException) {
        // A broken connection may end halfway through a line. The watchdog owns its deadline.
    }
}
