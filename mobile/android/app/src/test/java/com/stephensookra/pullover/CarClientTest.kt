package com.stephensookra.pullover

import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.net.InetAddress

class CarClientTest {
    @Test fun acceptsLocalAddressesAndRejectsPublicOrAmbiguousAddresses() {
        for (host in listOf("127.0.0.1", "10.0.2.2", "172.31.0.1", "192.168.1.5", "169.254.4.4", "[::1]", "[fd00::2]")) {
            val address = CarAddress.parse("http://$host:8090")
            assertEquals("http://$host:8090", address.url)
            assertEquals(1, address.addresses().size)
        }
        assertEquals("http://dash.local:8090", CarAddress.parse("dash.local").url)
        for (address in listOf(
            "https://127.0.0.1", "192.168.1.1.example.org", "http://8.8.8.8", "http://[2001:4860::8888]",
            "http://user@localhost", "127.1", "http://localhost:99999",
            "http://localhost/state", "http://localhost?code=1", "http://localhost#code",
        )) {
            assertThrows(address, IllegalArgumentException::class.java) { CarAddress.parse(address) }
        }
    }

    @Test fun usesPort8090WhenTheAddressNamesNoPort() {
        for (input in listOf("192.168.1.5", "http://192.168.1.5", "http://192.168.1.5/", "dash.local", "[fd00::2]")) {
            assertEquals(input, 8090, CarAddress.parse(input).port)
        }
        assertEquals("http://localhost:8090", CarAddress.parse("localhost").url)
        assertEquals(8080, CarAddress.parse("192.168.1.5:8080").port)
        assertEquals("Enter the car address, such as http://192.168.1.10:8090.", CarAddress.FORMAT)
    }

    @Test fun acceptsOnlyTheCarNetworkRanges() {
        val accepted = listOf(
            "localhost", "127.0.0.1", "127.9.9.9", "10.0.0.1", "10.255.255.254", "172.16.0.1", "172.31.255.254",
            "192.168.0.1", "192.168.255.254", "169.254.0.1", "[::1]", "[fd00::1]", "[fdff:1:2::3]",
            "[fe80::1]", "[febf::1]", "dash.local", "DASH.LOCAL",
        )
        for (host in accepted) CarAddress.parse("http://$host:8090")
        val refused = listOf(
            "9.255.255.255", "11.0.0.1", "172.15.255.255", "172.32.0.1", "192.167.1.1", "192.169.1.1",
            "169.253.1.1", "169.255.1.1", "8.8.8.8", "0.0.0.0", "100.64.0.1", "224.0.0.1", "255.255.255.255",
            "[fc00::1]", "[fec0::1]", "[fe7f::1]", "[ff02::1]", "[2001:db8::1]", "[::ffff:8.8.8.8]", "[::]",
            "example.org", "car.local.example.org", "192.168.1.1.example.org", "localhost.example.org",
        )
        for (host in refused) {
            val error = assertThrows(host, IllegalArgumentException::class.java) { CarAddress.parse("http://$host:8090") }
            assertEquals(host, CarAddress.NOT_LOCAL, error.message)
        }
    }

    @Test fun saysWhyAnAddressIsRefused() {
        fun message(input: String) =
            assertThrows(input, IllegalArgumentException::class.java) { CarAddress.parse(input) }.message
        for (input in listOf("ftp://192.168.1.5", "ws://localhost:8090", "pullover://192.168.1.5")) {
            assertEquals(input, CarAddress.HTTP_ONLY, message(input))
        }
        // https has its own reason, even for an address that would pass as http.
        for (input in listOf("https://192.168.1.5:8090", "HTTPS://dash.local", "https://localhost", "https://8.8.8.8")) {
            assertEquals(input, CarAddress.NO_HTTPS, message(input))
        }
        assertEquals("The car bridge does not use https. Start the car address with http://.", CarAddress.NO_HTTPS)
        for (input in listOf(
            "", "http://", "127.1", "http://256.1.1.1", "http://user@localhost", "http://localhost:99999",
            "http://localhost:0", "http://localhost/state", "http://localhost?code=1", "http://localhost#code",
            "http://[fe80::1%25wlan0]:8090", "http://exa mple.local",
            "http://010.0.0.1:8090", "http://192.168.01.5", "http://00.0.0.0", "http://2130706433",
        )) {
            assertEquals(input, CarAddress.FORMAT, message(input))
        }
        assertEquals(CarAddress.NOT_LOCAL, message("http://8.8.8.8:8090"))
        assertEquals(CarAddress.NOT_LOCAL, message("example.org"))
    }

    @Test fun aScannedAddressPassesTheSameRule() {
        for (raw in listOf(
            "http://8.8.8.8:8090?code=A13B", "http://example.org:8090 A13B", "http://[2001:db8::1]:8090?code=A13B",
        )) {
            val error = assertThrows(raw, IllegalArgumentException::class.java) { PairingQr.parse(raw) }
            assertEquals(raw, CarAddress.NOT_LOCAL, error.message)
        }
        assertThrows(IllegalArgumentException::class.java) { PairingQr.parse("https://192.168.1.20:8090?code=A13B") }
        assertEquals("http://[fd00::2]:8090", PairingQr.parse("http://[fd00::2]:8090?code=A13B").address.url)
    }

    @Test fun parsesDashQrWithoutTreatingItsCodeAsAnEndpoint() {
        val qr = PairingQr.parse("http://192.168.1.20:8090?code=A13B")
        assertEquals("http://192.168.1.20:8090", qr.address.url)
        assertEquals("A13B", qr.code)
        assertEquals("A13B", PairingQr.parse("http://dash.local:8090 A13B").code)
        assertThrows(IllegalArgumentException::class.java) {
            PairingQr.parse("http://example.org:8090?code=A13B")
        }
    }

    @Test fun readsMultilineStateHeartbeatAndMalformedStateOverSse() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val data = sample.lines().joinToString("\n") { "data: $it" }
            server.enqueue(
                MockResponse().setHeader("Content-Type", "text/event-stream")
                    .setChunkedBody(": keepalive\n\nevent: state\n$data\n\nevent: state\ndata: {\n\n", 16),
            )
            val signals = mutableListOf<StreamSignal>()
            runBlocking {
                withTimeout(5_000) { client(server).stream { signals.add(it) } }
            }
            assertEquals(
                listOf(StreamSignal.Heartbeat, StreamSignal.State(Protocol.state(sample)), StreamSignal.Error),
                signals,
            )
            val request = server.takeRequest()
            assertEquals("/state", request.path)
            assertEquals("127.0.0.1:${server.port}", request.getHeader("Host"))
            assertEquals("text/event-stream", request.getHeader("Accept"))
        }
    }

    @Test fun stopsReadingAStreamAfterBadData() {
        val later = sample.replace("\"seq\":1042", "\"seq\":1043")
        val signals = readAll("event: state\ndata: ${flat(sample)}\n\nevent: state\ndata: {\n\nevent: state\ndata: ${flat(later)}\n\n")
        assertEquals(listOf(StreamSignal.State(Protocol.state(sample)), StreamSignal.Error), signals)
        for (bad in listOf(
            sample.replace("\"v\":1", "\"v\":2"),
            sample.replace("\"side\":\"right\",", ""),
            sample.replace("\"seq\":1042", "\"seq\":-1"),
        )) {
            assertEquals(bad, listOf(StreamSignal.Error), readAll("data: ${flat(bad)}\n\n: later\n\n"))
        }
    }

    @Test fun aBadHttpAnswerOnTheStateStreamIsALinkErrorAndIsNotFollowed() {
        val answers = listOf(
            MockResponse().setResponseCode(500).setHeader("Content-Type", "text/event-stream").setBody(": hi\n\n"),
            MockResponse().setResponseCode(204),
            MockResponse().setHeader("Content-Type", "application/json").setBody(flat(sample)),
            MockResponse().setBody(": no content type\n\n"),
            MockResponse().setResponseCode(302).setHeader("Location", "/state"),
            MockResponse().setResponseCode(307).setHeader("Location", "http://127.0.0.1:1/state"),
        )
        for (answer in answers) {
            MockWebServer().use { server ->
                server.start(InetAddress.getByName("127.0.0.1"), 0)
                server.enqueue(answer)
                server.enqueue(
                    MockResponse().setHeader("Content-Type", "text/event-stream").setBody("data: ${flat(sample)}\n\n"),
                )
                val signals = mutableListOf<StreamSignal>()
                runBlocking { withTimeout(5_000) { client(server).stream { signals.add(it) } } }
                assertEquals(answer.status, listOf<StreamSignal>(StreamSignal.Error), signals)
                assertEquals(answer.status, 1, server.requestCount)
            }
        }
    }

    @Test fun linkErrorFromOneStreamClearsOnTheFirstValidFrameOfTheNextConnection() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val later = sample.replace("\"seq\":1042", "\"seq\":1043")
            fun events(body: String) = MockResponse().setHeader("Content-Type", "text/event-stream").setBody(body)
            server.enqueue(events("data: ${flat(sample)}\n\ndata: {\n\ndata: ${flat(later)}\n\n"))
            server.enqueue(events(": hello\n\ndata: ${flat(sample)}\n\n"))
            val car = client(server)
            val tracker = StateLink(0)
            val links = mutableListOf<Link>()
            var now = 0L
            // The same loop as a live drive: every signal in order, then the stream is closed.
            repeat(2) {
                runBlocking {
                    withTimeout(5_000) { car.stream { links.add(tracker.signal(it, ++now).link) } }
                }
                links.add(tracker.closed(++now).link)
            }
            assertEquals(
                listOf(Link.STATE, Link.ERROR, Link.ERROR, Link.ERROR, Link.STATE, Link.STATE),
                links,
            )
            assertEquals(Protocol.state(sample), tracker.view.frame)
            assertEquals(2, server.requestCount)
        }
    }

    @Test fun postsSideWithProtocolVersionAndShowsRefusalUnchanged() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            server.enqueue(
                MockResponse().setResponseCode(202).setBody("""{"accepted":false,"reason":"warning active"}"""),
            )
            val reply = runBlocking { client(server).settings(Side.left) }
            assertEquals(SettingsReply(false, "warning active"), reply)
            val request = server.takeRequest()
            assertEquals("POST", request.method)
            assertEquals("/settings", request.path)
            assertEquals("""{"v":1,"side":"left"}""", request.body.readUtf8())
        }
    }

    @Test fun readsASettingsReplyUpToTheCapAndNoFurther() {
        val reply = """{"accepted":true,"reason":"ok"}"""
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val atCap = reply + " ".repeat((MAX_SETTINGS_REPLY_BYTES - reply.length).toInt())
            server.enqueue(MockResponse().setResponseCode(202).setBody(atCap))
            assertEquals(SettingsReply(true, "ok"), runBlocking { client(server).settings(Side.right) })

            // One byte more, and the same valid object at the front does not get through.
            server.enqueue(MockResponse().setResponseCode(202).setBody("$atCap "))
            val error = assertThrows(ProtocolError::class.java) {
                runBlocking { client(server).settings(Side.right) }
            }
            assertEquals(SETTINGS_REPLY_TOO_LARGE, error.message)
        }
    }

    @Test fun stopsReadingASettingsReplyThatNeverEnds() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            // 8 MiB with no length header, sent in chunks. The phone must stop near the cap.
            val endless = Buffer().writeUtf8("""{"accepted":true,"reason":"""").writeUtf8("x".repeat(8 * 1024 * 1024))
            server.enqueue(MockResponse().setResponseCode(202).setChunkedBody(endless, 1024))
            val error = assertThrows(ProtocolError::class.java) {
                runBlocking { withTimeout(4_000) { client(server).settings(Side.left) } }
            }
            assertEquals(SETTINGS_REPLY_TOO_LARGE, error.message)
        }
    }

    @Test fun neverFollowsRedirectsFromTheCar() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            server.enqueue(
                MockResponse().setResponseCode(307).setHeader("Location", "/unexpected"),
            )
            server.enqueue(MockResponse().setResponseCode(202).setBody("""{"accepted":true,"reason":""}"""))
            val error = assertThrows(ProtocolError::class.java) {
                runBlocking { client(server).settings(Side.right) }
            }
            assertEquals("QNX returned HTTP 307", error.message)
            assertEquals(1, server.requestCount)
        }
    }

    @Test fun dropsTheStreamWithLinkErrorOnALineLongerThanTheLineLimit() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val endless = "x".repeat((MAX_SSE_LINE_BYTES + 1).toInt())
            val valid = "event: state\ndata: ${sample.lines().joinToString(" ")}\n\n"
            server.enqueue(
                MockResponse().setHeader("Content-Type", "text/event-stream")
                    .setChunkedBody("event: state\ndata: $endless\n\n$valid", 4096),
            )
            val signals = mutableListOf<StreamSignal>()
            runBlocking {
                withTimeout(5_000) { client(server).stream { signals.add(it) } }
            }
            // The state after the oversized line is never read: the stream ends at the error.
            assertEquals(listOf(StreamSignal.Error), signals)
        }
    }

    @Test fun showsLinkErrorWhenOneEventIsLargerThanTheEventLimitInUtf8Bytes() {
        // Each line is 14,006 UTF-8 bytes but only 7,006 characters, so only a byte count catches it.
        val line = "data: " + "é".repeat(7_000)
        val event = List(5) { line }.joinToString("\n", postfix = "\n\n")
        val valid = "event: state\ndata: ${sample.lines().joinToString(" ")}\n\n"
        assertEquals(listOf(StreamSignal.Error), readAll("event: state\n$event$valid"))
    }

    @Test fun resetsTheEventBudgetAtEveryDispatch() {
        // Three padded events of about 40 KiB each, 120 KiB in all, each under the event limit.
        val padding = List(4) { "id: " + "p".repeat(10_000) }.joinToString("\n", postfix = "\n\n")
        val valid = "event: state\ndata: ${sample.lines().joinToString(" ")}\n\n"
        assertEquals(
            listOf(StreamSignal.State(Protocol.state(sample))),
            readAll(padding.repeat(3) + valid),
        )
    }

    private fun readAll(stream: String): List<StreamSignal> {
        val signals = mutableListOf<StreamSignal>()
        runBlocking { readEvents(Buffer().writeUtf8(stream)) { signals.add(it) } }
        return signals
    }

    private fun flat(json: String) = json.lines().joinToString("") { it.trim() }

    private fun client(server: MockWebServer) = CarClient(CarAddress.parse("127.0.0.1:${server.port}"))
}
