package com.stephensookra.pullover

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.google.gson.Strictness
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.io.IOException
import java.io.StringReader

const val LINK_TIMEOUT_MS = 1_500L

enum class Warning { INCONCLUSIVE, LISTENING, SIREN, CLEARING, NO_SOUND, HELD, RESTARTING, STATE_DOWN }
enum class Pattern { wail, yelp, hilo, none }
enum class Trend { closer, passing, steady, unknown }
enum class Reference { OK, LOST, NONE }
enum class Ai { ON, OFF, OFFLINE }
enum class Side { right, left }
/** Where the sound comes from. NONE: no input is selected on the car, shown as "No input". */
enum class Source { LIVE, REPLAY, MIXED, NONE }

data class StateFrame(
    val sequence: Long,
    val bootId: String,
    val warning: Warning,
    val sinceMs: Long,
    val ageMs: Long,
    val pattern: Pattern,
    val trend: Trend,
    val reference: Reference,
    val ai: Ai,
    val side: Side,
    val source: Source,
    val processes: Map<String, Long>,
    val qnx: String,
)

data class SettingsReply(val accepted: Boolean, val reason: String)
// `recorded` is what `source` said when the run was recorded, before the replay label replaced it.
data class ReplayFrame(val timeMs: Long, val frame: StateFrame, val recorded: Source = Source.REPLAY)

class ProtocolError(message: String) : IOException(message)

object Protocol {
    fun state(text: String): StateFrame = state(json(text))

    fun replay(text: String): ReplayFrame {
        val data = json(text)
        val recorded = state(data)
        return ReplayFrame(data.natural("t_ms"), recorded.copy(source = Source.REPLAY), recorded.source)
    }

    fun settings(text: String): SettingsReply {
        val data = json(text)
        val accepted = data.get("accepted")
        if (accepted?.isJsonPrimitive != true || !accepted.asJsonPrimitive.isBoolean) {
            throw ProtocolError("Invalid accepted field")
        }
        return SettingsReply(accepted.asBoolean, data.string("reason"))
    }

    private fun state(data: JsonObject): StateFrame {
        if (data.natural("v") != 1L) throw ProtocolError("Unsupported protocol version")
        val processes = data.get("procs")?.takeIf(JsonElement::isJsonObject)?.asJsonObject
            ?: throw ProtocolError("Invalid procs field")
        return StateFrame(
            sequence = data.natural("seq"),
            bootId = data.string("boot_id").ifBlank { throw ProtocolError("Empty boot_id") },
            warning = data.choice("state"),
            sinceMs = data.natural("since_ms"),
            ageMs = data.natural("age_ms"),
            pattern = data.choice("pattern"),
            trend = data.choice("trend"),
            reference = data.choice("ref"),
            ai = data.choice("ai"),
            side = data.choice("side"),
            source = data.choice("source"),
            processes = processes.keySet().associateWith(processes::natural),
            qnx = data.string("qnx"),
        )
    }

    private fun json(text: String): JsonObject {
        val reader = JsonReader(StringReader(text)).apply { strictness = Strictness.STRICT }
        try {
            val value = JsonParser.parseReader(reader)
            if (!value.isJsonObject || reader.peek() != JsonToken.END_DOCUMENT) {
                throw ProtocolError("Expected one JSON object")
            }
            return value.asJsonObject
        } catch (error: ProtocolError) {
            throw error
        } catch (_: Exception) {
            throw ProtocolError("Malformed JSON")
        }
    }
}

private fun JsonObject.string(name: String): String {
    val value = get(name)
    if (value?.isJsonPrimitive != true || !value.asJsonPrimitive.isString) {
        throw ProtocolError("Invalid $name field")
    }
    return value.asString
}

private val integer = Regex("0|[1-9][0-9]*")

private fun JsonObject.natural(name: String): Long {
    val value = get(name)
    if (value?.isJsonPrimitive != true || !value.asJsonPrimitive.isNumber) {
        throw ProtocolError("Invalid $name field")
    }
    val raw = value.asString
    return raw.takeIf(integer::matches)?.toLongOrNull() ?: throw ProtocolError("Invalid $name field")
}

private inline fun <reified T : Enum<T>> JsonObject.choice(name: String): T {
    val value = string(name)
    return enumValues<T>().firstOrNull { it.name == value } ?: throw ProtocolError("Invalid $name field")
}

enum class Link { CONNECTING, STATE, LOST, ERROR }

/**
 * How long the client waits before it connects again: 250 ms, doubling to 2,000 ms after
 * repeated failures. The dash uses the same numbers. The wait starts over only after a stream
 * that kept a state current for 5 s in one piece (state frames or heartbeats, with no LINK LOST
 * and no LINK ERROR in between) and did not end in LINK ERROR.
 * A failed connection, a read that timed out and a stream that gave one frame all count as failures.
 */
class RetryWait {
    private var nextMs = MIN_MS

    // The unbroken run of a current state on this stream: where it began and its last contact.
    private var firstStateMs: Long? = null
    private var lastGoodMs: Long? = null

    /** One signal of the current stream was handled. [link] is what it left on screen. */
    fun seen(link: Link, nowMs: Long) {
        val last = lastGoodMs
        // The 5 s must be in one piece. LINK LOST (1,500 ms with no contact), LINK ERROR and a
        // stream with no state yet all start the count again.
        if (link != Link.STATE || (last != null && nowMs - last >= LINK_TIMEOUT_MS)) firstStateMs = null
        if (link != Link.STATE) {
            lastGoodMs = null
            return
        }
        if (firstStateMs == null) firstStateMs = nowMs
        lastGoodMs = nowMs
    }

    /** The stream ended. [failed]: it ended in LINK ERROR. Returns the wait before the next one. */
    fun ended(failed: Boolean): Long {
        val first = firstStateMs
        val last = lastGoodMs
        // One valid frame is not health: a stream that gives a frame and then dies would
        // reconnect at the shortest wait for ever.
        val good = !failed && first != null && last != null && last - first >= HEALTHY_MS
        firstStateMs = null
        lastGoodMs = null
        if (good) nextMs = MIN_MS
        val wait = nextMs
        nextMs = minOf(nextMs * 2, MAX_MS)
        return wait
    }

    companion object {
        const val MIN_MS = 250L
        const val MAX_MS = 2_000L

        /** A stream must keep a state current this long before its end counts as a fresh start. */
        const val HEALTHY_MS = 5_000L
    }
}

data class DriveView(val link: Link, val frame: StateFrame? = null, val source: Source = Source.LIVE)

/** An older state and the time the link last confirmed it. Shown only with its age. */
data class Recall(val warning: Warning, val atMs: Long, val source: Source)

/**
 * What the link remembers besides the current view. `lastKnown` is the state before RESTARTING
 * or STATE_DOWN. `lastAlert` is a SIREN or CLEARING that was on screen when the link broke; a
 * stale clear state is never kept. `silentSinceMs` is the last contact, including a heartbeat.
 */
data class LinkMemory(
    val silentSinceMs: Long,
    val lastKnown: Recall? = null,
    val lastAlert: Recall? = null,
    val frameAtMs: Long? = null,
)

/**
 * The client link rules of docs/STATE-PROTOCOL.md as one reducer. The transport feeds it stream
 * opens and closes, state frames, heartbeats and errors; nothing here touches the network or the
 * clock. docs/contract/vectors.json holds the cases every client must pass (ContractTest).
 *
 * LINK LOST: 1,500 ms with no state frame and no heartbeat. Any valid state frame clears it, a
 * resend of the last frame included. A heartbeat clears it too: back to the state when the
 * stream has given one, and to CONNECTING when it has not, because a heartbeat on a new stream
 * can not prove what the state is. A closed stream shows CONNECTING, never a stale state.
 *
 * LINK ERROR: bad data from the car. It holds through silence, heartbeats and later frames on
 * the same stream. It clears only on the first valid state frame of a new stream.
 */
class StateLink(startMs: Long, source: Source = Source.LIVE) {
    var view = DriveView(Link.CONNECTING, source = source)
        private set
    var memory = LinkMemory(startMs)
        private set
    private var contactMs = startMs
    private var lastFrame: StateFrame? = null
    private var lastBootFrame: StateFrame? = null
    private var lastFrameAtMs: Long? = null
    private var lastGoodMs: Long? = null
    private var lastKnown: Recall? = null
    private val retiredBoots = mutableSetOf<String>()

    // True from the start and after a stream opens or closes, until a state frame arrives. A
    // heartbeat on a new stream can not prove what the state is.
    private var needsState = true

    // True from a link error until a new stream opens.
    private var errorOnStream = false

    // True from a link error until a valid state frame is accepted.
    private var errored = false

    /**
     * True when the client must close the stream it is reading: LINK ERROR came from this
     * stream, and nothing more on it counts. Only a new stream ([opened]) ends it.
     */
    val refusesStream: Boolean get() = errorOnStream

    /** One transport signal, in the order the stream gave it. */
    fun signal(signal: StreamSignal, nowMs: Long): DriveView = when (signal) {
        StreamSignal.Opened -> opened(nowMs)
        is StreamSignal.State -> state(signal.frame, nowMs)
        StreamSignal.Heartbeat -> heartbeat(nowMs)
        StreamSignal.Error -> error(nowMs)
    }

    fun state(frame: StateFrame, nowMs: Long): DriveView {
        expire(nowMs)
        // Nothing the broken stream sends after the error is trusted.
        if (errorOnStream) return view
        val last = lastFrame
        if (frame.bootId in retiredBoots) return error(nowMs)
        // Before its first state the bridge reports "none". It has not seen a new boot yet.
        val noBoot = frame.warning == Warning.STATE_DOWN && frame.bootId == "none"
        val previous = if (noBoot) last else lastBootFrame
        if (previous != null && frame.bootId == previous.bootId) {
            if (frame.sequence < previous.sequence) return error(nowMs)
            if (frame.sequence == previous.sequence && frame != previous) return error(nowMs)
        } else if (!noBoot && previous != null) {
            retiredBoots.add(previous.bootId)
        }
        if (!noBoot) lastBootFrame = frame
        if (frame != last) {
            if (frame.warning in serviceStates) {
                if (last != null && last.warning !in serviceStates) {
                    lastKnown = Recall(last.warning, lastGoodMs ?: nowMs, last.source)
                }
            } else {
                lastKnown = null
            }
            lastFrame = frame
            // A resend keeps the first arrival time: its since_ms was counted from there.
            lastFrameAtMs = nowMs
        }
        return confirm(frame, nowMs)
    }

    fun heartbeat(nowMs: Long): DriveView {
        expire(nowMs)
        // A heartbeat never clears LINK ERROR, on the failed stream or on a new one.
        if (errored) return view
        contactMs = nowMs
        val frame = lastFrame
        if (needsState || frame == null) return waiting()
        return confirm(frame, nowMs)
    }

    fun error(nowMs: Long): DriveView {
        contactMs = nowMs
        errorOnStream = true
        errored = true
        view = DriveView(Link.ERROR, source = view.source)
        memory = broken()
        return view
    }

    /** A new stream answered with valid headers. Its first state frame is still to come. */
    fun opened(nowMs: Long): DriveView {
        expire(nowMs)
        errorOnStream = false
        needsState = true
        return view
    }

    /** The stream ended or the client closed it. A state that was on show is no longer current. */
    fun closed(nowMs: Long): DriveView {
        expire(nowMs)
        needsState = true
        return if (view.link == Link.STATE) waiting() else view
    }

    fun remainingMs(nowMs: Long): Long = (LINK_TIMEOUT_MS - (nowMs - contactMs)).coerceAtLeast(0)

    fun expire(nowMs: Long): DriveView {
        // Silence never turns LINK ERROR into LINK LOST.
        if (!errored && remainingMs(nowMs) == 0L && view.link != Link.LOST) {
            view = DriveView(Link.LOST, source = view.source)
            memory = broken()
        }
        return view
    }

    // CONNECTING: the link is alive, but this stream has given no state yet.
    private fun waiting(): DriveView {
        view = DriveView(Link.CONNECTING, source = view.source)
        memory = broken()
        return view
    }

    private fun confirm(frame: StateFrame, nowMs: Long): DriveView {
        contactMs = nowMs
        lastGoodMs = nowMs
        needsState = false
        errored = false
        view = DriveView(Link.STATE, frame, frame.source)
        memory = LinkMemory(nowMs, lastKnown = lastKnown, frameAtMs = lastFrameAtMs)
        return view
    }

    private fun broken(): LinkMemory {
        val good = lastGoodMs
        val frame = lastFrame
        val alert = if (good != null && frame != null && frame.warning in recallOnLinkScreen) {
            Recall(frame.warning, good, frame.source)
        } else {
            null
        }
        return LinkMemory(contactMs, lastAlert = alert)
    }

    private companion object {
        val serviceStates = setOf(Warning.RESTARTING, Warning.STATE_DOWN)
        val recallOnLinkScreen = setOf(Warning.SIREN, Warning.CLEARING)
    }
}
