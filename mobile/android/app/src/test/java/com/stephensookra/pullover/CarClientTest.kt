package com.stephensookra.pullover

import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import okio.Source
import okio.Timeout
import okio.buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException
import java.net.InetAddress
import java.util.concurrent.TimeUnit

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
            "", "http://", "http://user@localhost", "http://user:pass@dash.local", "http://localhost:99999",
            "http://localhost:0", "http://localhost/state", "http://localhost?code=1", "http://localhost#code",
            "http://[fe80::1%25wlan0]:8090", "http://exa mple.local",
        )) {
            assertEquals(input, CarAddress.FORMAT, message(input))
        }
        // A host that is not one of the local forms, however it is spelled. A short, octal-looking
        // or single-number IPv4 form is refused, not guessed, and so is IPv4 inside IPv6.
        for (input in listOf(
            "http://8.8.8.8:8090", "example.org", "http://dash.local.example", "http://dash..local",
            "127.1", "http://256.1.1.1", "http://010.0.0.1:8090", "http://192.168.01.5", "http://00.0.0.0",
            "http://0177.0.0.1", "http://2130706433", "http://[::ffff:127.0.0.1]", "http://[::ffff:10.0.0.1]:8090",
            "http://[fc00::1]",
        )) {
            assertEquals(input, CarAddress.NOT_LOCAL, message(input))
        }
    }

    @Test fun readsTheThreePairingFormsAndNothingElse() {
        val long = "A".repeat(32)
        val accepted = listOf(
            Triple("http://192.168.1.20:8090", "http://192.168.1.20:8090", null),
            Triple("http://192.168.1.20:8090/", "http://192.168.1.20:8090", null),
            Triple(" http://dash.local:8090\n", "http://dash.local:8090", null),
            Triple("http://10.0.2.2", "http://10.0.2.2:8090", null),
            Triple("http://192.168.1.20:8090/?pair=AB12", "http://192.168.1.20:8090", "AB12"),
            Triple("http://192.168.1.20:8090?pair=ab-12", "http://192.168.1.20:8090", "ab-12"),
            Triple("http://[fd00::2]:8090/?pair=$long", "http://[fd00::2]:8090", long),
            Triple("pullover://pair?url=http%3A%2F%2F192.168.1.20%3A8090&code=AB12", "http://192.168.1.20:8090", "AB12"),
            Triple("pullover://pair?code=QX7K&url=http%3A%2F%2F10.0.0.5%3A9000", "http://10.0.0.5:9000", "QX7K"),
            Triple("PULLOVER://pair?url=http%3A%2F%2F%5Bfd00%3A%3A2%5D%3A8090&code=Z9", "http://[fd00::2]:8090", "Z9"),
            Triple("pullover://pair?url=http://10.0.0.5:9000&code=7", "http://10.0.0.5:9000", "7"),
        )
        for ((raw, url, code) in accepted) {
            val qr = PairingQr.parse(raw)
            assertEquals(raw, url, qr.address.url)
            assertEquals(raw, code, qr.code)
        }
        fun message(raw: String) =
            assertThrows(raw, IllegalArgumentException::class.java) { PairingQr.parse(raw) }.message
        for (raw in listOf(
            "", "hello", "192.168.1.20:8090", "dash.local", "{\"code\":\"AB12\"}",
            "http://192.168.1.20:8090?code=A13B", "http://192.168.1.20:8090/?x=1&pair=AB12",
            "pullover://pair?code=AB12", "pullover://pair",
            "pullover://pair?url=http%3A%2F%2F10.0.0.5&code=AB12&code=ZZ",
            "pullover://pair?url=http%3A%2F%2F10.0.0.5&code=AB12&extra=1",
            "pullover://other?url=http%3A%2F%2F10.0.0.5&code=AB12",
            "pullover://pair/x?url=http%3A%2F%2F10.0.0.5&code=AB12",
            "pullover://pair?url=http%3A%2F%2F10.0.0.5&code=AB12#top",
            "pullover:pair?url=http%3A%2F%2F10.0.0.5&code=AB12",
            "pullover://pair?url=%ZZ&code=AB12", "pullover://pair?url=10.0.0.5%3A9000&code=AB12",
        )) {
            assertEquals(raw, PairingQr.NOT_A_CAR, message(raw))
        }
        for (raw in listOf(
            "http://192.168.1.20:8090/?pair=", "http://192.168.1.20:8090/?pair=A B", "http://192.168.1.20:8090/?pair=AB_12",
            "http://192.168.1.20:8090/?pair=A$long", "http://192.168.1.20:8090/?pair=AB12&x=1",
            "pullover://pair?url=http%3A%2F%2F10.0.0.5&code=", "pullover://pair?url=http%3A%2F%2F10.0.0.5&code=AB%2D12",
            // A pairing link with no code at all: a link is for pairing, so the code is what is missing.
            "pullover://pair?url=http%3A%2F%2F10.0.0.5%3A9000",
        )) {
            assertEquals(raw, PairingQr.BAD_CODE, message(raw))
        }
        // The old forms with a bare code are gone, and a path is still refused.
        assertEquals(CarAddress.FORMAT, message("http://192.168.1.20:8090 A13B"))
        assertEquals(CarAddress.FORMAT, message("http://192.168.1.20:8090/state?pair=AB12"))
        assertEquals(
            CarAddress.FORMAT,
            message("pullover://pair?url=http%3A%2F%2F10.0.0.5%3A9000%2F%3Fpair%3DZZ&code=AB12"),
        )
    }

    @Test fun aScannedAddressPassesTheSameRuleInEveryForm() {
        fun message(raw: String) =
            assertThrows(raw, IllegalArgumentException::class.java) { PairingQr.parse(raw) }.message
        for (raw in listOf(
            "http://8.8.8.8:8090", "http://example.org:8090/?pair=A13B", "http://[2001:db8::1]:8090/?pair=A13B",
            "pullover://pair?url=http%3A%2F%2Fevil.example%3A8080&code=AB12",
            "pullover://pair?url=http%3A%2F%2F192.168.1.1.example.org&code=AB12",
        )) {
            assertEquals(raw, CarAddress.NOT_LOCAL, message(raw))
        }
        for (raw in listOf(
            "https://192.168.1.20:8090", "https://192.168.1.20:8090/?pair=A13B",
            "pullover://pair?url=https%3A%2F%2F10.0.0.5&code=AB12",
        )) {
            assertEquals(raw, CarAddress.NO_HTTPS, message(raw))
        }
    }

    @Test fun sendsTheCodeOnSettingsRequestsAndNeverOnTheStateStream() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            server.enqueue(MockResponse().setHeader("Content-Type", "text/event-stream").setBody(": hi\n\n"))
            server.enqueue(MockResponse().setResponseCode(202).setBody("""{"accepted":true,"reason":""}"""))
            server.enqueue(MockResponse().setHeader("Content-Type", "text/event-stream").setBody(": hi\n\n"))
            val car = client(server, "AB-12")
            runBlocking {
                withTimeout(5_000) {
                    car.stream { true }
                    car.settings(Side.left)
                    car.stream { true }
                }
            }
            val first = server.takeRequest()
            assertEquals("GET /state", "${first.method} ${first.path}")
            assertEquals(null, first.getHeader("Authorization"))
            val second = server.takeRequest()
            assertEquals("POST /settings", "${second.method} ${second.path}")
            assertEquals("Bearer AB-12", second.getHeader("Authorization"))
            assertEquals(null, server.takeRequest().getHeader("Authorization"))
        }
    }

    @Test fun withNoCodeItSendsNoSettingsRequest() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            server.enqueue(MockResponse().setResponseCode(202).setBody("""{"accepted":true,"reason":""}"""))
            val car = client(server, null)
            assertEquals(false, car.paired)
            assertEquals(true, client(server, "K7Q2").paired)
            val error = assertThrows(SettingsDenied::class.java) { runBlocking { car.settings(Side.left) } }
            assertEquals(Presenter.SETTINGS_NEED_CODE, error.message)
            assertEquals(0, server.requestCount)
        }
    }

    @Test fun showsTheCarsAnswerToTheCodeAsAPlainMessage() {
        val answers = mapOf(401 to Presenter.CODE_NOT_ACCEPTED, 403 to Presenter.NO_CODE_ON_CAR)
        for ((status, message) in answers) {
            MockWebServer().use { server ->
                server.start(InetAddress.getByName("127.0.0.1"), 0)
                server.enqueue(
                    MockResponse().setResponseCode(status).setBody("""{"accepted":true,"reason":"ignored"}"""),
                )
                val error = assertThrows(SettingsDenied::class.java) {
                    runBlocking { client(server).settings(Side.right) }
                }
                assertEquals(message, error.message)
                assertEquals(1, server.requestCount)
            }
        }
        // Any other status is a settings error, not an answer. (429 has its own rule: see the busy car test.)
        for (status in listOf(200, 400, 500)) {
            MockWebServer().use { server ->
                server.start(InetAddress.getByName("127.0.0.1"), 0)
                server.enqueue(MockResponse().setResponseCode(status).setBody("""{"accepted":true,"reason":""}"""))
                val error = assertThrows(ProtocolError::class.java) {
                    runBlocking { client(server).settings(Side.right) }
                }
                assertEquals("QNX returned HTTP $status", error.message)
            }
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
                listOf(StreamSignal.Opened, StreamSignal.Heartbeat, StreamSignal.State(Protocol.state(sample)), StreamSignal.Error),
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

    @Test fun anAnswerThatAsksForARetryIsALinkErrorAndIsNotRetriedByTheHttpLibrary() {
        // The HTTP library would send the request again by itself after these, with no wait.
        val answers = listOf(
            MockResponse().setResponseCode(503).setHeader("Retry-After", "0"),
            MockResponse().setResponseCode(503).setHeader("Retry-After", "0").setHeader("Content-Type", "text/event-stream"),
            MockResponse().setResponseCode(408).setHeader("Connection", "close"),
        )
        for (answer in answers) {
            MockWebServer().use { server ->
                server.start(InetAddress.getByName("127.0.0.1"), 0)
                server.enqueue(answer)
                server.enqueue(
                    MockResponse().setHeader("Content-Type", "text/event-stream").setBody("data: ${flat(sample)}\n\n"),
                )
                val tracker = StateLink(0)
                val shown = mutableListOf<Link>()
                runBlocking {
                    withTimeout(5_000) { client(server).follow(tracker) { shown.add(tracker.signal(it, 1).link) } }
                }
                // The fault shows and holds, and the next request waits for the client's own backoff.
                assertEquals(answer.status, listOf(Link.ERROR), shown)
                assertTrue(answer.status, tracker.refusesStream)
                assertEquals(answer.status, 1, server.requestCount)
            }
        }
    }

    @Test fun aSettingsRequestIsSentOnceEvenWhenTheAnswerAsksForARetry() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            server.enqueue(MockResponse().setResponseCode(503).setHeader("Retry-After", "0"))
            server.enqueue(MockResponse().setResponseCode(202).setBody("""{"accepted":true,"reason":""}"""))
            val error = assertThrows(ProtocolError::class.java) {
                runBlocking { client(server).settings(Side.left) }
            }
            assertEquals("QNX returned HTTP 503", error.message)
            assertEquals(1, server.requestCount)
        }
    }

    @Test fun aBusyCarIsAskedOnceMoreAfterOneSecond() {
        val accepted = """{"accepted":true,"reason":"side set to left"}"""
        fun busy() = MockResponse().setResponseCode(429).setBody("too many wrong codes; try again in a second")
        // answers: what the car sends, in order. Returns the result or the error, the waits and the requests.
        fun ask(vararg answers: MockResponse): Triple<Any, List<Long>, List<String?>> = MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            answers.forEach(server::enqueue)
            // One more good answer than any case may use: a request too many would take it.
            server.enqueue(MockResponse().setResponseCode(202).setBody(accepted))
            val waits = mutableListOf<Long>()
            val result: Any = try {
                runBlocking { withTimeout(5_000) { client(server).settings(Side.left) { waits += it } } }
            } catch (error: IOException) {
                error
            }
            val sent = List(server.requestCount) { server.takeRequest() }
            assertEquals(List(sent.size) { "POST /settings" }, sent.map { "${it.method} ${it.path}" })
            Triple(result, waits, sent.map { it.getHeader("Authorization") })
        }
        // 429 and then the answer: one wait of one second, the same request with the same code, and the answer counts.
        ask(busy(), MockResponse().setResponseCode(202).setBody(accepted)).let { (result, waits, sent) ->
            assertEquals(SettingsReply(true, "side set to left"), result)
            assertEquals(listOf(1_000L), waits)
            assertEquals(listOf<String?>("Bearer K7Q2", "Bearer K7Q2"), sent)
        }
        // 429 twice: no third request. The message names the cause and what to do.
        ask(busy(), busy()).let { (result, waits, sent) ->
            assertTrue(result.toString(), result is SettingsDenied)
            assertEquals("The car is busy. Try again in a second.", (result as SettingsDenied).message)
            assertEquals(Presenter.CAR_BUSY, result.message)
            assertEquals(listOf(1_000L), waits)
            assertEquals(2, sent.size)
        }
        // A refused code or a car with no code is never asked again: more tries would only add wrong codes.
        for ((code, message) in listOf(401 to Presenter.CODE_NOT_ACCEPTED, 403 to Presenter.NO_CODE_ON_CAR)) {
            ask(MockResponse().setResponseCode(code)).let { (result, waits, sent) ->
                assertEquals(message, (result as SettingsDenied).message)
                assertEquals(emptyList<Long>(), waits)
                assertEquals(1, sent.size)
            }
            // The same when it is the answer to the one retry.
            ask(busy(), MockResponse().setResponseCode(code)).let { (result, waits, sent) ->
                assertEquals(message, (result as SettingsDenied).message)
                assertEquals(listOf(1_000L), waits)
                assertEquals(2, sent.size)
            }
        }
        // Any other failure is not retried either.
        ask(MockResponse().setResponseCode(500)).let { (result, waits, sent) ->
            assertEquals("QNX returned HTTP 500", (result as ProtocolError).message)
            assertEquals(emptyList<Long>() to 1, waits to sent.size)
        }
    }

    @Test fun anAnswerThatFollowsAnEarlierAnswerIsNeverAStateStream() {
        val request = Request.Builder().url("http://bridge.invalid:8090/state").build()
        fun answer(code: Int, type: String? = "text/event-stream", prior: Response? = null) =
            Response.Builder().request(request).protocol(okhttp3.Protocol.HTTP_1_1).code(code).message("x")
                .body(": hb\n\n".toResponseBody(type?.toMediaType())).priorResponse(prior).build()
        assertTrue(answer(200).isStateStream())
        assertTrue(answer(200, "text/event-stream; charset=utf-8").isStateStream())
        for (bad in listOf(answer(503), answer(204), answer(200, "application/json"), answer(200, null))) {
            assertFalse(bad.code.toString(), bad.isStateStream())
        }
        // The library sent a second request by itself. Whatever came back, the first answer was a fault.
        val first = Response.Builder().request(request).protocol(okhttp3.Protocol.HTTP_1_1).code(503).message("x").build()
        assertFalse(answer(200, prior = first).isStateStream())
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
            var shown: StateFrame? = null
            var now = 0L
            // The same loop as a live drive: every signal in order, then the stream is closed.
            repeat(2) {
                runBlocking {
                    withTimeout(5_000) {
                        car.follow(tracker) {
                            val view = tracker.signal(it, ++now)
                            links.add(view.link)
                            shown = view.frame
                        }
                    }
                }
                links.add(tracker.closed(++now).link)
            }
            assertEquals(
                listOf(
                    Link.CONNECTING, Link.STATE, Link.ERROR, Link.ERROR,
                    Link.ERROR, Link.ERROR, Link.STATE, Link.CONNECTING,
                ),
                links,
            )
            assertEquals(Protocol.state(sample), shown)
            assertNull(tracker.view.frame)
            assertEquals(2, server.requestCount)
        }
    }

    @Test fun theClientClosesAStreamAfterAFrameTheSequenceRuleRefuses() {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val back = sample.replace("\"seq\":1042", "\"seq\":1041")
            val later = sample.replace("\"seq\":1042", "\"seq\":1043")
            fun events(body: String) = MockResponse().setHeader("Content-Type", "text/event-stream").setBody(body)
            // The car keeps the first stream open and keeps sending for far longer than the test waits.
            val open = "data: ${flat(sample)}\n\ndata: ${flat(back)}\n\ndata: ${flat(later)}\n\n" + ": hb\n\n".repeat(60_000)
            server.enqueue(events(open).throttleBody(512, 50, TimeUnit.MILLISECONDS))
            server.enqueue(events(": hb\n\ndata: ${flat(sample)}\n\n"))
            val car = client(server)
            val tracker = StateLink(0)
            val links = mutableListOf<Link>()
            var shown: StateFrame? = null
            var now = 0L
            repeat(2) {
                runBlocking {
                    withTimeout(5_000) {
                        car.follow(tracker) {
                            val view = tracker.signal(it, ++now)
                            links.add(view.link)
                            shown = view.frame
                        }
                    }
                }
                links.add(tracker.closed(++now).link)
            }
            // Stream one: it opens, the state, the refused frame, and the client closes it there.
            // Stream two: it opens, a heartbeat alone clears nothing and does not close the new
            // stream, the state clears the error, and the stream ends.
            assertEquals(
                listOf(
                    Link.CONNECTING, Link.STATE, Link.ERROR, Link.ERROR,
                    Link.ERROR, Link.ERROR, Link.STATE, Link.CONNECTING,
                ),
                links,
            )
            assertEquals(Protocol.state(sample), shown)
            assertNull(tracker.view.frame)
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

    @Test fun readsLinesEndedByCrLfOrCrLfAlike() {
        val state = StreamSignal.State(Protocol.state(sample))
        val one = flat(sample)
        for (end in listOf("\n", "\r\n", "\r")) {
            val stream = "event: state${end}data: $one$end$end: hb$end${end}event: heartbeat${end}data: {\"v\":1}$end$end"
            assertEquals(
                end.replace("\r", "CR").replace("\n", "LF"),
                listOf(state, StreamSignal.Heartbeat, StreamSignal.Heartbeat),
                readAll(stream),
            )
        }
        // One stream may mix them. CRLF is one line end, never a line end and a blank line.
        assertEquals(listOf(state, state), readAll("data: $one\r\n\r\ndata: $one\r\rjunk"))
        assertEquals(listOf(StreamSignal.Heartbeat, state), readAll(": hb\r\ndata: $one\n\r"))
    }

    @Test fun aLoneCrStateIsNotSwallowedWhileHeartbeatsKeepTheOldStateCurrent() {
        val listening = flat(sample).replace("\"state\":\"SIREN\"", "\"state\":\"LISTENING\"").replace("\"seq\":1042", "\"seq\":1043")
        val tracker = StateLink(0)
        var now = 0L
        val shown = mutableListOf<Warning?>()
        runBlocking {
            readEvents(Buffer().writeUtf8("data: ${flat(sample)}\n\n: hb\n\nevent: state\rdata: $listening\r\r: hb\n\n: hb\n\n")) {
                shown.add(tracker.signal(it, ++now).frame?.warning)
                true
            }
        }
        // The siren ends when the car says so. It is not held on screen by the heartbeats after it.
        assertEquals(listOf(Warning.SIREN, Warning.SIREN, Warning.LISTENING, Warning.LISTENING, Warning.LISTENING), shown)
    }

    @Test fun aCrAtTheEndOfOneReadAndAnLfAtTheStartOfTheNextAreOneLineEnd() {
        val state = StreamSignal.State(Protocol.state(sample))
        val one = flat(sample)
        // The reader gets these pieces one at a time, as a network read would hand them over.
        val pieces = listOf("data: $one\r", "\n\r", "\n: hb\r", ": hb\r", "\rdata: $one\r", "\r")
        val signals = mutableListOf<StreamSignal>()
        runBlocking { readEvents(inPieces(pieces).buffer()) { signals.add(it) } }
        assertEquals(listOf(state, StreamSignal.Heartbeat, StreamSignal.Heartbeat, state), signals)
        // Read as two line ends, the CR and LF after "event: state" would end the event before its data.
        val split = mutableListOf<StreamSignal>()
        runBlocking {
            readEvents(inPieces(listOf("event: state\r", "\ndata: $one\r", "\n\r", "\n")).buffer()) { split.add(it) }
        }
        assertEquals(listOf<StreamSignal>(state), split)
    }

    @Test fun aStateThatEndsWithALoneCrShowsAtOnceWithoutWaitingForTheNextByte() {
        val state = StreamSignal.State(Protocol.state(sample))
        val signals = mutableListOf<StreamSignal>()
        // How many signals the reader had given each time it asked the network for more bytes.
        val givenAtEachRead = mutableListOf<Int>()
        val source = inPieces(listOf("data: ${flat(sample)}\r\r", ": hb\r")) { givenAtEachRead += signals.size }
        runBlocking { readEvents(source.buffer()) { signals.add(it) } }
        assertEquals(listOf(state, StreamSignal.Heartbeat), signals)
        // The siren is on screen before the reader waits for the car's next byte. A reader that holds
        // the last CR back, in case an LF follows, would show it one heartbeat late.
        assertEquals(listOf(0, 1, 2), givenAtEachRead)
    }

    @Test fun theLineLimitHoldsForEveryLineEnd() {
        val long = "x".repeat((MAX_SSE_LINE_BYTES + 1).toInt())
        val fits = "x".repeat((MAX_SSE_LINE_BYTES - 6).toInt())
        val state = StreamSignal.State(Protocol.state(sample))
        val line = "data: ${flat(sample)}".padEnd(16 * 1024)
        assertEquals(MAX_SSE_LINE_BYTES, line.toByteArray().size.toLong())
        for (end in listOf("\n", "\r\n", "\r")) {
            assertEquals(listOf(state), readAll("$line$end$end"))
            assertEquals(listOf(StreamSignal.Error), readAll("$line $end$end"))
            assertEquals(listOf(StreamSignal.Error), readAll("data: $long$end$end"))
            // A line of exactly the limit is read. It is not a state, so the event is bad data, not a long line.
            assertEquals(listOf(StreamSignal.Error), readAll("data: $fits$end$end: hb$end"))
            assertEquals(listOf(StreamSignal.Heartbeat), readAll(": $fits$end"))
        }
        assertEquals(listOf(StreamSignal.Error), readAll("data: $long"))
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
            assertEquals(listOf(StreamSignal.Opened, StreamSignal.Error), signals)
        }
    }

    @Test fun showsLinkErrorWhenOneEventIsLargerThanTheEventLimitInUtf8Bytes() {
        // Each line is 14,006 UTF-8 bytes but only 7,006 characters, so only a byte count catches it.
        val line = "data: " + "é".repeat(7_000)
        val event = List(5) { line }.joinToString("\n", postfix = "\n\n")
        val valid = "event: state\ndata: ${sample.lines().joinToString(" ")}\n\n"
        assertEquals(listOf(StreamSignal.Error), readAll("event: state\n$event$valid"))
    }

    @Test fun theEventLimitCountsEveryByteOnTheWireCrLfIncluded() {
        // "event: heartbeat" with CRLF is 18 bytes, each filler line is its length plus 2, the blank line is 2.
        fun event(lineLength: Int) =
            "event: heartbeat\r\n" + ("x".repeat(lineLength) + "\r\n").repeat(4) + "\r\n"
        assertEquals(MAX_SSE_EVENT_BYTES.toInt(), event(16_377).length)
        // Exactly the limit is read. One byte more is too much.
        assertEquals(listOf<StreamSignal>(StreamSignal.Heartbeat), readAll(event(16_377)))
        assertEquals(listOf<StreamSignal>(StreamSignal.Error), readAll(event(16_378)))
        // 32,759 short lines with CRLF are 98,297 bytes on the wire, far over the limit.
        assertEquals(
            listOf<StreamSignal>(StreamSignal.Error),
            readAll("event: heartbeat\r\n" + "x\r\n".repeat(32_759) + "\r\n"),
        )
        // The same count holds for LF and for a lone CR, one byte per line end.
        for (end in listOf("\n", "\r")) {
            fun one(lineLength: Int) = "event: heartbeat$end" + ("x".repeat(lineLength) + end).repeat(4) + end
            assertEquals(MAX_SSE_EVENT_BYTES.toInt(), one(16_378).length + 2)
            assertEquals(end, listOf<StreamSignal>(StreamSignal.Heartbeat), readAll(one(16_378)))
        }
    }

    @Test fun theEventLimitDoesNotDependOnWhereAReadSplitsTheStream() {
        val max = MAX_SSE_EVENT_BYTES.toInt()
        // A heartbeat event of exactly [total] bytes on the wire, every line end a CRLF:
        // "event: heartbeat" (18 with its CRLF), four filler lines, and the blank line (2).
        fun event(total: Int): String {
            val filler = total - 18 - 2 - 4 * 2
            val each = filler / 4
            val lines = List(3) { "x".repeat(each) } + "x".repeat(filler - 3 * each)
            return ("event: heartbeat\r\n" + lines.joinToString("") { "$it\r\n" } + "\r\n").also { assertEquals(total, it.length) }
        }
        val small = "event: heartbeat\r\n\r\n"
        val heartbeat: StreamSignal = StreamSignal.Heartbeat
        val error: StreamSignal = StreamSignal.Error
        fun read(pieces: List<String>): List<StreamSignal> {
            val signals = mutableListOf<StreamSignal>()
            runBlocking { readEvents(inPieces(pieces.filter { it.isNotEmpty() }).buffer()) { signals.add(it) } }
            return signals
        }
        // Every way to cut the stream in two near a place where a cut could matter: the first 24
        // bytes, 24 bytes each side of where [around] starts and ends. A cut can fall between any CR and its LF.
        fun cuts(stream: String, vararg around: Int) =
            (listOf(0, stream.length) + around.toList()).flatMap { (it - 24)..(it + 24) }.filter { it in 1 until stream.length }.distinct()
        var tried = 0
        fun check(stream: String, want: List<StreamSignal>, vararg around: Int) {
            for (cut in cuts(stream, *around)) {
                tried++
                assertEquals("cut at $cut of ${stream.length}", want, read(listOf(stream.take(cut), stream.drop(cut))))
            }
        }
        val atLimit = event(max)
        val over = event(max + 1)
        // Alone: exactly the limit is read and one byte more is refused, wherever the cut falls.
        check(atLimit, listOf(heartbeat))
        check(over, listOf(error))
        // After another event: a cut between that event's last CR and LF must not move the LF's
        // byte into this event.
        check(small + atLimit, listOf(heartbeat, heartbeat), small.length)
        check(small + over, listOf(heartbeat, error), small.length)
        // Before another event: the LF of the blank line belongs to the event it ends.
        check(atLimit + small, listOf(heartbeat, heartbeat), atLimit.length)
        check(over + small, listOf(error), over.length)
        check(atLimit + atLimit, listOf(heartbeat, heartbeat), atLimit.length)
        check(atLimit + over, listOf(heartbeat, error), atLimit.length)
        // Comment lines are not counted, and a cut inside a comment's CRLF does not count its LF either.
        val comment = ": hb\r\n"
        check(comment + atLimit, listOf(heartbeat, heartbeat), comment.length)
        check(comment + over, listOf(heartbeat, error), comment.length)
        val inside = "event: heartbeat\r\n".length
        check(atLimit.take(inside) + comment + atLimit.drop(inside), listOf(heartbeat, heartbeat), inside, inside + comment.length)
        check(over.take(inside) + comment + over.drop(inside), listOf(heartbeat, error), inside, inside + comment.length)
        // A comment between the last counted line and the blank line. A cut can put that line's LF
        // in the same read as the comment: the LF still counts for the event. The comment is a
        // heartbeat while the event is within the limit, and the blank line then takes it over.
        val beforeBlank = over.length - 2
        check(over.take(beforeBlank) + comment + "\r\n", listOf(heartbeat, error), beforeBlank, beforeBlank + comment.length)
        check(atLimit.take(max - 2) + comment + "\r\n", listOf(heartbeat, heartbeat), max - 2, max - 2 + comment.length)
        assertTrue("cuts tried: $tried", tried >= 900)
        // One byte per read: every CR is alone at the end of what has arrived.
        assertEquals(listOf(heartbeat), read(atLimit.map { it.toString() }))
        assertEquals(listOf(error), read(over.map { it.toString() }))
        // The same with a lone CR as the line end: one byte per line end, nothing follows the CR.
        val loneCr = atLimit.replace("\r\n", "\r")
        assertEquals(listOf(heartbeat), read(listOf(loneCr.dropLast(1), "\r")))
        assertEquals(listOf(heartbeat, heartbeat), read(listOf(loneCr.dropLast(1), "\r", small)))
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

    @Test fun commentHeartbeatsDoNotCountTowardTheEventLimit() {
        val state = StreamSignal.State(Protocol.state(sample))
        val valid = "event: state\ndata: ${flat(sample)}\n\n"
        // 80 comment lines of 1,000 bytes with no blank line between them: 80 KB, over the 64 KiB
        // event limit. A comment is a heartbeat, not part of an event.
        val comments = (": " + "h".repeat(998) + "\n").repeat(80)
        assertEquals(List(80) { StreamSignal.Heartbeat } + state, readAll(comments + valid))
        // Comments between the lines of one event do not use up that event's budget either.
        val padded = "event: state\n" + comments + "data: ${flat(sample)}\n\n"
        assertEquals(List(80) { StreamSignal.Heartbeat } + state, readAll(padded))
        // A comment line is still held to the line limit.
        val long = ": " + "h".repeat(MAX_SSE_LINE_BYTES.toInt()) + "\n"
        assertEquals(listOf(StreamSignal.Error), readAll(long + valid))
    }

    private fun readAll(stream: String): List<StreamSignal> {
        val signals = mutableListOf<StreamSignal>()
        runBlocking { readEvents(Buffer().writeUtf8(stream)) { signals.add(it) } }
        return signals
    }

    private fun flat(json: String) = json.lines().joinToString("") { it.trim() }

    /** A source that gives one piece per read, so a line end can be split across reads. */
    private fun inPieces(pieces: List<String>, onRead: () -> Unit = {}): Source = object : Source {
        private val left = ArrayDeque(pieces)
        override fun read(sink: Buffer, byteCount: Long): Long {
            onRead()
            val piece = left.removeFirstOrNull() ?: return -1
            sink.writeUtf8(piece)
            return piece.length.toLong()
        }
        override fun timeout() = Timeout.NONE
        override fun close() = Unit
    }

    private fun client(server: MockWebServer, code: String? = "K7Q2") =
        CarClient(CarAddress.parse("127.0.0.1:${server.port}"), code)
}
