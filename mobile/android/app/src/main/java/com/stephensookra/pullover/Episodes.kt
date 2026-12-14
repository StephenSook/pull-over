package com.stephensookra.pullover

/** One siren as the drive log keeps it. `seenMs` is when the link last showed it as current. */
data class SirenEpisode(
    val id: String,
    val startedWallMs: Long,
    val startedMs: Long,
    val bootId: String,
    val source: Source,
    val pattern: Pattern,
    /** What the drive log shows as the source. */
    val label: String,
    val seenMs: Long,
)

/** A drive-log write: the episode and how long it has lasted so far. Same id, same log row. */
data class EpisodeWrite(val episode: SirenEpisode, val durationMs: Long)

/**
 * Turns the views of one drive into drive-log entries. One siren is one entry. Nothing here
 * touches the clock, the database or the alert: the session feeds it every view it publishes.
 *
 * A link break is not the end of a siren, and it is not proof the siren went on. While the link
 * is down no siren is current here, so nothing shows or sounds as SIREN. The entry is held: when
 * the link shows SIREN again within 10 s, on the same boot, with the same source and with no
 * other state from the car in between, it is the same siren and the same entry goes on.
 * Otherwise the entry keeps the length of its last verified frame and the next siren is a new
 * entry. The source is part of the rule because an entry carries one source label: LIVE and
 * MIXED sound are not the same evidence, so they are never one entry.
 */
class SirenEpisodes(private val newId: () -> String) {
    var active: SirenEpisode? = null
        private set

    // The siren that was current when the link broke. It can still go on.
    private var held: SirenEpisode? = null

    /**
     * [view] is what the screen shows now, null when the drive ended. [fromStateEvent]: a state
     * frame from the car made this view. [label] is asked only when a new episode starts, with its first frame.
     * A source change closes one entry and starts the next in the same frame.
     */
    fun update(
        view: DriveView?, nowMs: Long, wallMs: Long, fromStateEvent: Boolean, label: (StateFrame) -> String,
    ): List<EpisodeWrite> = buildList {
        val siren = view?.frame?.takeIf { it.warning == Warning.SIREN }
        val old = active
        if (old != null && (siren == null || old.bootId != siren.bootId || old.source != siren.source)) {
            // A broken link gives no evidence that the siren lasted past the last verified frame.
            if (fromStateEvent && view?.link == Link.STATE && view.frame?.bootId == old.bootId) {
                add(EpisodeWrite(old, nowMs - old.startedMs))
            }
            active = null
            // The link broke with the siren on: hold the entry. A state from the car ends it.
            held = old.takeIf { view != null && view.link != Link.STATE }
        }
        if (view == null || view.link == Link.STATE) {
            // The drive ended, or the car gave its state: a held entry goes on now or never.
            val resumed = held?.takeIf {
                siren != null && active == null && it.bootId == siren.bootId && it.source == siren.source &&
                    nowMs - it.seenMs <= RESUME_MS
            }
            held = null
            if (resumed != null) active = resumed
        }
        if (siren == null) return@buildList
        val episode = active ?: SirenEpisode(
            newId(), wallMs, nowMs, siren.bootId, siren.source, siren.pattern, label(siren), nowMs,
        )
        val current = episode.copy(
            pattern = if (episode.pattern == Pattern.none) siren.pattern else episode.pattern,
            seenMs = nowMs,
        )
        active = current
        if (fromStateEvent) add(EpisodeWrite(current, nowMs - current.startedMs))
    }

    companion object {
        /** A siren that comes back this soon after a link break, on the same boot, is the same siren. */
        const val RESUME_MS = 10_000L
    }
}
