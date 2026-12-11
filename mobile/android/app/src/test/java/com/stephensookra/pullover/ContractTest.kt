package com.stephensookra.pullover

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.net.InetAddress

/**
 * The shared cases of docs/contract/vectors.json, read from the repository file itself. The dash
 * and the iPhone app pass the same file, so the three clients can not drift apart. Each case runs
 * through the code a live drive uses: the stream reader, the link reducer and the two parsers.
 */
class ContractTest {
    private val file = File("../../../docs/contract/vectors.json")
    private val vectors: JsonObject by lazy {
        assertTrue("The contract vectors are missing at ${file.absolutePath}", file.isFile)
        JsonParser.parseString(file.readText()).asJsonObject
    }

    // The reason ids of docs/contract/README.md, for each message this app shows.
    private val reasons = mapOf(
        CarAddress.FORMAT to "invalid_address",
        PairingQr.NOT_A_CAR to "invalid_address",
        CarAddress.HTTP_ONLY to "http_only",
        CarAddress.NO_HTTPS to "http_only",
        CarAddress.NOT_LOCAL to "host_not_allowed",
        PairingQr.BAD_CODE to "invalid_code",
    )

    private fun reason(error: IllegalArgumentException, input: String): String =
        reasons[error.message] ?: throw AssertionError("$input: no reason id for \"${error.message}\"")

    @Test fun readsEveryPairingPayloadAsTheContractSays() {
        val cases = vectors.getAsJsonArray("pairing")
        assertTrue(cases.size() >= 15)
        for (case in cases.map(JsonElement::getAsJsonObject)) {
            val input = case.get("input").asString
            val expect = case.getAsJsonObject("expect")
            val got = try {
                val qr = PairingQr.parse(input)
                JsonObject().apply {
                    addProperty("url", qr.address.url)
                    if (qr.code == null) add("code", com.google.gson.JsonNull.INSTANCE) else addProperty("code", qr.code)
                }
            } catch (error: IllegalArgumentException) {
                JsonObject().apply { addProperty("reason", reason(error, input)) }
            }
            assertEquals(input, expect, got)
        }
    }

    @Test fun checksEveryCarAddressAsTheContractSays() {
        val cases = vectors.getAsJsonArray("addresses")
        assertTrue(cases.size() >= 32)
        for (case in cases.map(JsonElement::getAsJsonObject)) {
            val input = case.get("input").asString
            val expect = case.getAsJsonObject("expect")
            val got = try {
                CarAddress.parse(input)
                JsonObject().apply { addProperty("ok", true) }
            } catch (error: IllegalArgumentException) {
                JsonObject().apply { addProperty("reason", reason(error, input)) }
            }
            assertEquals(input, expect, got)
        }
    }

    @Test fun judgesEveryStateFrameAsTheContractSays() {
        val frames = vectors.getAsJsonObject("frames")
        assertTrue(frames.size() >= 22)
        for (name in frames.keySet()) {
            val case = frames.getAsJsonObject(name)
            val link = StateLink(0)
            link.signal(StreamSignal.Opened, 0)
            case.get("after")?.let { feed(link, it.asString, 1) }
            assertEquals(name, expected(case), feed(link, name, 2))
        }
    }

    @Test fun followsEveryLinkCaseAsTheContractSays() {
        val links = vectors.getAsJsonObject("links")
        assertTrue(links.size() >= 4)
        follow(links)
    }

    /** The rules the protocol marks SHOULD. This app follows every one of them. */
    @Test fun followsEveryShouldLinkCaseOfTheContract() {
        val links = vectors.getAsJsonObject("should_links") ?: throw AssertionError("vectors.json has no should_links")
        assertTrue(links.keySet().toString(), "retired_boot" in links.keySet())
        follow(links)
    }

    private fun follow(links: JsonObject) {
        for (name in links.keySet()) {
            val link = StateLink(0)
            val steps = links.getAsJsonArray(name).map(JsonElement::getAsJsonObject)
            assertTrue(name, steps.isNotEmpty())
            for ((index, step) in steps.withIndex()) {
                val at = step.get("at_ms").asLong
                val got = when (val type = step.get("type").asString) {
                    "open" -> link.signal(StreamSignal.Opened, at).link
                    "close" -> link.closed(at).link
                    "heartbeat" -> stream(link, ": heartbeat\n\n", at)
                    "tick" -> link.expire(at).link
                    "frame" -> feed(link, step.get("frame").asString, at)
                    "http_status" -> answer(link, at, status = step.get("status").asInt)
                    "content_type" -> answer(link, at, contentType = step.get("content_type").asString)
                    else -> throw AssertionError("$name step $index: unknown event type $type")
                }
                assertEquals("$name step $index at $at ms", expected(step), got)
            }
        }
    }

    private fun expected(case: JsonObject): Link = when (val word = case.get("expect").asString) {
        "LIVE" -> Link.STATE
        "CONNECTING" -> Link.CONNECTING
        "LOST" -> Link.LOST
        "ERROR" -> Link.ERROR
        else -> throw AssertionError("unknown link result $word")
    }

    /** The raw text of a named frame: a fresh copy of base_frame with `omit` or `set` applied, or `text`. */
    private fun text(name: String): String {
        val case = vectors.getAsJsonObject("frames").getAsJsonObject(name) ?: throw AssertionError("no frame $name")
        case.get("text")?.let { return it.asString }
        val frame = vectors.getAsJsonObject("base_frame").deepCopy()
        case.get("omit")?.let { assertTrue(name, frame.remove(it.asString) != null) }
        case.getAsJsonObject("set")?.let { set -> for (key in set.keySet()) frame.add(key, set.get(key)) }
        return frame.toString()
    }

    /** One state event with this frame, through the reader of a live stream. */
    private fun feed(link: StateLink, name: String, at: Long): Link = stream(link, "event: state\ndata: ${text(name)}\n\n", at)

    private fun stream(link: StateLink, events: String, at: Long): Link {
        var signals = 0
        runBlocking {
            readEvents(Buffer().writeUtf8(events)) {
                signals++
                link.signal(it, at)
                true
            }
        }
        assertEquals("one event, one signal: $events", 1, signals)
        return link.view.link
    }

    /** The car answers the state read with these headers. The client reads it as a live drive does. */
    private fun answer(link: StateLink, at: Long, status: Int = 200, contentType: String = "text/event-stream"): Link {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val response = MockResponse().setResponseCode(status).setHeader("Content-Type", contentType)
                .setHeader("Location", "http://127.0.0.1:${server.port}/elsewhere")
            // 204 and 304 carry no body. Every other answer offers a heartbeat the client must not read.
            if (status != 204 && status != 304) response.setBody(": heartbeat\n\n")
            server.enqueue(response)
            val car = CarClient(CarAddress.parse("127.0.0.1:${server.port}"))
            runBlocking { withTimeout(5_000) { car.follow(link) { link.signal(it, at) } } }
            if (server.requestCount != 1) fail("the client made ${server.requestCount} requests")
        }
        return link.view.link
    }
}
