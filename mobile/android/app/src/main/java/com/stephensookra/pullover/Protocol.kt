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
enum class Source { LIVE, REPLAY, MIXED }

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

data class DriveView(val link: Link, val frame: StateFrame? = null, val source: Source = Source.LIVE)

/** An older state and the time the link last confirmed it. Shown only with its age. */
data class Recall(val warning: Warning, val atMs: Long)

/**
 * What the link remembers besides the current view. `lastKnown` is the state before RESTARTING
 * or STATE_DOWN. `lastAlert` is a SIREN or CLEARING that was on screen when the link broke; a
 * stale clear state is never kept. `silentSinceMs` is when the link last confirmed a state.
 */
data class LinkMemory(
    val silentSinceMs: Long,
    val lastKnown: Recall? = null,
    val lastAlert: Recall? = null,
    val frameAtMs: Long? = null,
)

class StateLink(startMs: Long, source: Source = Source.LIVE) {
    var view = DriveView(Link.CONNECTING, source = source)
        private set
    var memory = LinkMemory(startMs)
        private set
    private var contactMs = startMs
    private var lastFrame: StateFrame? = null
    private var lastGoodMs: Long? = null
    private var lastKnown: Recall? = null
    private val retiredBoots = mutableSetOf<String>()

    fun state(frame: StateFrame, nowMs: Long): DriveView {
        expire(nowMs)
        val last = lastFrame
        if (frame.bootId in retiredBoots) return error(nowMs)
        if (last != null && frame.bootId == last.bootId) {
            if (frame.sequence < last.sequence) return error(nowMs)
            if (frame.sequence == last.sequence) {
                return if (frame == last) heartbeat(nowMs) else error(nowMs)
            }
        } else if (last != null) {
            retiredBoots.add(last.bootId)
        }
        if (frame.warning in serviceStates) {
            if (last != null && last.warning !in serviceStates) {
                lastKnown = Recall(last.warning, lastGoodMs ?: nowMs)
            }
        } else {
            lastKnown = null
        }
        lastFrame = frame
        contactMs = nowMs
        lastGoodMs = nowMs
        view = DriveView(Link.STATE, frame, frame.source)
        memory = LinkMemory(nowMs, lastKnown = lastKnown, frameAtMs = nowMs)
        return view
    }

    fun heartbeat(nowMs: Long): DriveView {
        expire(nowMs)
        contactMs = nowMs
        if (view.link == Link.STATE) {
            lastGoodMs = nowMs
            memory = memory.copy(silentSinceMs = nowMs)
        }
        return view
    }

    fun error(nowMs: Long): DriveView {
        contactMs = nowMs
        view = DriveView(Link.ERROR, source = view.source)
        memory = broken()
        return view
    }

    fun remainingMs(nowMs: Long): Long = (LINK_TIMEOUT_MS - (nowMs - contactMs)).coerceAtLeast(0)

    fun expire(nowMs: Long): DriveView {
        if (remainingMs(nowMs) == 0L && view.link != Link.LOST) {
            view = DriveView(Link.LOST, source = view.source)
            memory = broken()
        }
        return view
    }

    private fun broken(): LinkMemory {
        val good = lastGoodMs
        val frame = lastFrame
        val alert = if (good != null && frame != null && frame.warning in recallOnLinkScreen) {
            Recall(frame.warning, good)
        } else {
            null
        }
        return LinkMemory(good ?: memory.silentSinceMs, lastAlert = alert)
    }

    private companion object {
        val serviceStates = setOf(Warning.RESTARTING, Warning.STATE_DOWN)
        val recallOnLinkScreen = setOf(Warning.SIREN, Warning.CLEARING)
    }
}
