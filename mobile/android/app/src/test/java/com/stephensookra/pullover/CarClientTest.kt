package com.stephensookra.pullover

import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.net.InetAddress

class CarClientTest {
    @Test fun acceptsLocalAddressesAndRejectsPublicOrAmbiguousAddresses() {
        for (host in listOf("127.0.0.1", "10.0.2.2", "172.31.0.1", "192.168.1.5", "169.254.4.4", "[::1]", "[fd00::2]")) {
            val address = CarAddress.parse("http://$host:8080")
            assertEquals("http://$host:8080", address.url)
            assertEquals(1, address.addresses().size)
        }
        assertEquals("http://dash.local:8080", CarAddress.parse("dash.local").url)
        for (address in listOf(
            "https://127.0.0.1", "192.168.1.1.example.org", "http://8.8.8.8", "http://[2001:4860::8888]",
            "http://user@localhost", "127.1", "http://localhost:99999",
            "http://localhost/state", "http://localhost?code=1", "http://localhost#code",
        )) {
            assertThrows(address, IllegalArgumentException::class.java) { CarAddress.parse(address) }
        }
    }

    @Test fun parsesDashQrWithoutTreatingItsCodeAsAnEndpoint() {
        val qr = PairingQr.parse("http://192.168.1.20:8090?code=A13B")
        assertEquals("http://192.168.1.20:8090", qr.address.url)
        assertEquals("A13B", qr.code)
        assertEquals("A13B", PairingQr.parse("http://dash.local:8090 A13B").code)
        assertThrows(IllegalArgumentException::class.java) {
            PairingQr.parse("http://example.org:8080?code=A13B")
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

    private fun client(server: MockWebServer) = CarClient(CarAddress.parse("127.0.0.1:${server.port}"))
}
