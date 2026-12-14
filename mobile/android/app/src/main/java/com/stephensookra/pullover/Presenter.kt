package com.stephensookra.pullover

// The words, shape and tone for every display, following the shared design reference
// (web/DESIGN.md sections 1.2, 5 and 7; working copy web/shared/view.ts). State words and lines
// are fixed across the dash and both phones. Pure Kotlin, so tests can check every rule.

/** The five tones of the warning screen. A tone never stands alone: every screen has a word and a shape. */
enum class Tone { CALM, ALERT, CAUTION, FAULT, LINK }

/** The twelve state shapes, drawn on a 100 grid (StateShapes.kt). Names match the dash. */
enum class StateShape { RING, ARROW_RIGHT, ARROW_LEFT, FADE, DIAMOND, MUTE, HOLD, RESTART, DOWN, UNLINK, ERROR, DOTS }

data class Fact(val name: String, val value: String)

data class ScreenView(
    /** Changes when the screen means something new. Used for announcements. */
    val key: String,
    val tone: Tone,
    val shape: StateShape,
    /** The state word, always upper case. */
    val word: String,
    /** The one thing to do, for SIREN only. */
    val action: String? = null,
    val line: String,
    /** An older state, always with its age. */
    val recall: String? = null,
    /** Source labels. Shown on every frame that has them. */
    val labels: List<String> = emptyList(),
    val notices: List<String> = emptyList(),
    /** Sound age, AI check, Stereo ref. */
    val facts: List<Fact> = emptyList(),
    /** The raw facts from the car, for the Details sheet. */
    val details: List<Fact> = emptyList(),
    /** "Watch the dash" on screens where this phone can not warn. */
    val reminder: String? = null,
    val alert: Boolean = false,
) {
    /** One sentence for TalkBack. Spoken when `key` or the notices change, not on every age tick. */
    val announcement: String
        get() = (listOfNotNull(word, action, line, recall, reminder) + notices + labels)
            .joinToString(". ") { it.trimEnd('.') } + "."
}

/** The ongoing notification: the state word, one line of text, and the source when it is not LIVE. */
data class NotificationWords(val title: String, val text: String, val label: String?)

object Presenter {
    const val WATCH_THE_DASH = "Watch the dash"
    const val AI_OFFLINE_NOTICE = "AI check offline. The audio detector runs without it"
    const val REF_LOST_NOTICE = "Stereo reference lost. Using unfiltered input"
    const val PLACEHOLDER_LABEL = "PLACEHOLDER, not a QNX run"

    /** The words for source NONE: the car has no input selected. */
    const val NO_INPUT_LABEL = "No input"

    /** The short word for a source that is not LIVE, for a notification. Null for LIVE. */
    fun sourceWord(source: Source): String? = when (source) {
        Source.LIVE -> null
        Source.REPLAY, Source.MIXED -> source.name
        Source.NONE -> NO_INPUT_LABEL
    }

    /** Where the bundled recorded run was made, and that its sound was recorded. */
    const val RECORDED_DETAIL =
        "QNX 8.0 guest in QEMU on a Mac. A recorded clip was played into the guest, not a live microphone."

    /**
     * The label that names a recorded QNX run by its file, shown with REPLAY while that run plays.
     * Null for a hand-made placeholder file, which is not a recorded run.
     */
    fun recordedLabel(asset: String): String? =
        if (asset.startsWith("PLACEHOLDER")) null else "Recorded QNX run: ${asset.removeSuffix(".jsonl")}"
    const val MIXED_SUFFIX = "song mixed in software"
    const val CAN_NOT_WARN = "This screen can not warn you now."
    const val PROTOTYPE_LINE = "Prototype. Advisory, not a safety system."
    const val PROTOTYPE_LONG = "Prototype, not for real-world use. Advisory, not a safety system."
    const val OPEN_TO_READ = "No password to read. Anyone on this network can read the state. " +
        "Changing settings needs the code on the car screen."
    const val SETTINGS_NEED_CODE = "Pair with the code on the car screen to change settings."
    const val CODE_NOT_ACCEPTED =
        "The car did not accept the code. End the drive and pair again with the code on the car screen."
    const val NO_CODE_ON_CAR = "The car has no pairing code set, so it takes no settings requests."

    /** The car answered 429 twice: it takes no settings requests for a moment after wrong codes. */
    const val CAR_BUSY = "The car is busy. Try again in a second."

    /** The alert frame steps once per period: one flash a second, under the protocol limit of three. */
    const val ALERT_STEP_MS = 1_000L
    const val MAX_FLASHES_PER_SECOND = 3

    /** One format for every age: "590 ms", "8.4 s", "42 s", "2 min 5 s". */
    fun age(ms: Long): String {
        val value = ms.coerceAtLeast(0)
        if (value < 1_000) return "$value ms"
        // One decimal, rounded to nearest like the dash (9,960 ms reads "10.0 s").
        val tenths = (value + 50) / 100
        if (value < 10_000) return "${tenths / 10}.${tenths % 10} s"
        val seconds = value / 1_000
        if (seconds < 60) return "$seconds s"
        return "${seconds / 60} min ${seconds % 60} s"
    }

    fun word(warning: Warning): String = when (warning) {
        Warning.INCONCLUSIVE -> "NOT SURE"
        Warning.LISTENING -> "LISTENING"
        Warning.SIREN -> "SIREN"
        Warning.CLEARING -> "CLEARING"
        Warning.NO_SOUND -> "NO SOUND"
        Warning.HELD -> "HELD"
        Warning.RESTARTING -> "RESTARTING"
        Warning.STATE_DOWN -> "STATE SERVICE DOWN"
    }

    fun pattern(pattern: Pattern): String = when (pattern) {
        Pattern.wail -> "Wail"
        Pattern.yelp -> "Yelp"
        Pattern.hilo -> "Hi-lo"
        Pattern.none -> ""
    }

    fun trend(trend: Trend): String = when (trend) {
        Trend.closer -> "Getting closer"
        Trend.passing -> "Passing"
        Trend.steady -> "Steady"
        Trend.unknown -> ""
    }

    /** The side to pull over to. It comes from the side setting, never from where the siren is. */
    fun action(side: Side): String = "PULL OVER ${side.name.uppercase()}"

    /**
     * REPLAY and MIXED are labelled on every frame that shows them; a placeholder replay says so
     * too, and a recorded QNX run names its recording ([recording], from [recordedLabel]).
     */
    fun labels(
        source: Source,
        placeholder: Boolean = false,
        recordedMixed: Boolean = false,
        recording: String? = null,
    ): List<String> {
        val labels = mutableListOf<String>()
        when (source) {
            Source.REPLAY -> labels += if (recordedMixed) "REPLAY, $MIXED_SUFFIX" else "REPLAY"
            Source.MIXED -> labels += "MIXED, $MIXED_SUFFIX"
            Source.NONE -> labels += NO_INPUT_LABEL
            Source.LIVE -> Unit
        }
        if (recording != null) labels += recording
        if (placeholder) labels += PLACEHOLDER_LABEL
        return labels
    }

    private const val LOG_LABEL_GAP = "; "

    /**
     * What the drive log keeps as the source of a siren episode: the same labels the screen showed
     * while it was heard. An entry from placeholder demo data keeps the word PLACEHOLDER, and a
     * run with the song mixed in software keeps that too.
     */
    fun logSource(
        source: Source,
        placeholder: Boolean = false,
        recordedMixed: Boolean = false,
        recording: String? = null,
    ): String =
        if (source == Source.LIVE && !placeholder && recording == null) {
            Source.LIVE.name
        } else {
            (labels(source, placeholder, recordedMixed, recording).ifEmpty { listOf(source.name) }).joinToString(LOG_LABEL_GAP)
        }

    /** The labels of a saved drive log entry, one per chip. Entries saved before this rule hold one word. */
    fun logLabels(saved: String): List<String> = saved.split(LOG_LABEL_GAP).filter(String::isNotBlank)

    /**
     * The words of the ongoing drive notification. No ages here, so it changes only when the state
     * does. The title is the state word alone, so a large font does not cut it; a source that is
     * not LIVE rides beside it as the label. The phone is never the safety path, so every state
     * where it can not warn starts with "Watch the dash": a closed notification shows one line.
     */
    fun notification(view: DriveView): NotificationWords {
        val label = sourceWord(view.source)
        val frame = view.frame
        val (word, text) = when {
            view.link == Link.CONNECTING -> "CONNECTING" to "Looking for the car."
            view.link == Link.ERROR -> "LINK ERROR" to "$WATCH_THE_DASH. Bad data from the car."
            view.link == Link.LOST || frame == null ->
                "LINK LOST" to "$WATCH_THE_DASH. This phone can not warn you now."
            else -> word(frame.warning) to when (frame.warning) {
                Warning.SIREN -> "${action(frame.side)}. $WATCH_THE_DASH."
                Warning.LISTENING -> "No siren warning."
                Warning.CLEARING -> "Siren fading. Keep looking."
                Warning.INCONCLUSIVE -> "The sound is not clear. Look around."
                Warning.NO_SOUND -> "$WATCH_THE_DASH. The mic hears nothing. No warnings now."
                Warning.HELD -> "$WATCH_THE_DASH. The listener is not answering."
                Warning.RESTARTING -> "$WATCH_THE_DASH. The listener is coming back."
                Warning.STATE_DOWN -> "$WATCH_THE_DASH. No warnings on this phone now."
            }
        }
        return NotificationWords(word, text, label)
    }

    private fun Recall.description(current: Source, nowMs: Long): String {
        val label = if (source == current) "" else " (${sourceWord(source) ?: source.name})"
        return "${word(warning)}$label, ${age(nowMs - atMs)} ago."
    }

    fun screen(
        view: DriveView,
        memory: LinkMemory,
        nowMs: Long,
        placeholder: Boolean = false,
        recordedMixed: Boolean = false,
        recording: String? = null,
    ): ScreenView {
        val labels = labels(view.source, placeholder, recordedMixed, recording)
        val heard = memory.lastAlert?.let {
            "Last heard: ${it.description(view.source, nowMs)}"
        }
        return when (view.link) {
            Link.CONNECTING -> ScreenView(
                key = "CONNECTING", tone = Tone.LINK, shape = StateShape.DOTS, word = "CONNECTING",
                // A stream that ended with an alert on: say what was last heard, with its age. Never the alert itself.
                line = "Looking for the car.", recall = heard, labels = labels,
            )
            Link.ERROR -> ScreenView(
                key = "LINK_ERROR", tone = Tone.LINK, shape = StateShape.ERROR, word = "LINK ERROR",
                line = "Bad data from the car. $CAN_NOT_WARN", recall = heard, labels = labels,
                reminder = WATCH_THE_DASH,
            )
            Link.LOST -> ScreenView(
                key = "LINK_LOST", tone = Tone.LINK, shape = StateShape.UNLINK, word = "LINK LOST",
                line = "No data for ${age(nowMs - memory.silentSinceMs)}. $CAN_NOT_WARN", recall = heard,
                labels = labels, reminder = WATCH_THE_DASH,
            )
            Link.STATE -> state(checkNotNull(view.frame), memory, nowMs, labels)
        }
    }

    private fun state(frame: StateFrame, memory: LinkMemory, nowMs: Long, labels: List<String>): ScreenView {
        val notices = buildList {
            if (frame.ai == Ai.OFFLINE) add(AI_OFFLINE_NOTICE)
            if (frame.reference == Reference.LOST) add(REF_LOST_NOTICE)
        }
        val facts = listOf(
            Fact("Sound age", age(frame.ageMs)),
            Fact("AI check", frame.ai.name),
            Fact("Stereo ref", frame.reference.name),
        )
        val since = frame.sinceMs + (nowMs - (memory.frameAtMs ?: nowMs)).coerceAtLeast(0)
        val details = listOf(
            Fact("State", frame.warning.name),
            Fact("In this state", age(since)),
            Fact("Side", frame.side.name),
            Fact("Seq", frame.sequence.toString()),
            Fact("Boot", frame.bootId),
            Fact("Source", frame.source.name),
            Fact("System", frame.qnx),
        ) + frame.processes.toSortedMap().map { (name, pid) -> Fact("pid $name", pid.toString()) }
        val known = memory.lastKnown?.let {
            "Last state: ${it.description(frame.source, nowMs)}"
        } ?: "Last state not known."

        fun make(
            tone: Tone, shape: StateShape, line: String, key: String = frame.warning.name,
            action: String? = null, recall: String? = null,
        ) = ScreenView(
            key = key, tone = tone, shape = shape, word = word(frame.warning), action = action, line = line,
            recall = recall, labels = labels, notices = notices, facts = facts, details = details,
            alert = frame.warning == Warning.SIREN,
        )

        return when (frame.warning) {
            Warning.SIREN -> {
                val extra = listOf(pattern(frame.pattern), trend(frame.trend)).filter(String::isNotEmpty)
                val line = if (extra.isEmpty()) "Siren detected." else extra.joinToString(". ") + "."
                make(
                    Tone.ALERT, if (frame.side == Side.left) StateShape.ARROW_LEFT else StateShape.ARROW_RIGHT,
                    line, key = "SIREN:${frame.side.name}:$line", action = action(frame.side),
                )
            }
            Warning.LISTENING -> make(Tone.CALM, StateShape.RING, "No siren warning.")
            Warning.CLEARING -> make(Tone.CAUTION, StateShape.FADE, "Siren fading. Keep looking.")
            Warning.INCONCLUSIVE -> make(Tone.CAUTION, StateShape.DIAMOND, "The sound is not clear. Look around.")
            Warning.NO_SOUND -> make(Tone.FAULT, StateShape.MUTE, "The mic hears nothing. No warnings now.")
            Warning.HELD -> make(
                Tone.FAULT, StateShape.HOLD,
                "The listener is not answering. Last sound ${age(frame.ageMs)} ago.",
            )
            Warning.RESTARTING -> make(
                Tone.FAULT, StateShape.RESTART, "The listener is coming back.", recall = known,
            )
            Warning.STATE_DOWN -> make(
                Tone.FAULT, StateShape.DOWN, "No warnings on this screen now.", recall = known,
            )
        }
    }
}
