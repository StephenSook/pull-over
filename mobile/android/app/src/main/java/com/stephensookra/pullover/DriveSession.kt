package com.stephensookra.pullover

import android.app.Application
import android.content.Context
import android.os.SystemClock
import androidx.room.Room
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import java.util.UUID

class PullOverApp : Application() {
    val drive by lazy { DriveSession(this) }
}

class DriveSession(private val context: Context) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val database by lazy { Room.databaseBuilder(context, DriveDatabase::class.java, "drives.db").build() }
    private val logWrites = Channel<DriveDatabase.Episode>(Channel.UNLIMITED)
    private val _logError = MutableStateFlow(false)
    val logError = _logError.asStateFlow()
    val episodes get() = database.episodes().observe()

    private val _view = MutableStateFlow<DriveView?>(null)
    val view = _view.asStateFlow()
    private val _mode = MutableStateFlow<Source?>(null)
    val mode = _mode.asStateFlow()
    // True while the bundled demo plays placeholder data, which is not a real QNX run.
    private val _placeholder = MutableStateFlow(false)
    val placeholder = _placeholder.asStateFlow()
    private val _settings = MutableStateFlow<String?>(null)
    val settings = _settings.asStateFlow()
    private var streamJob: Job? = null
    private var watchdog: Job? = null
    private var settingsJob: Job? = null
    private var client: CarClient? = null
    private var link: StateLink? = null
    private var activeEpisode: ObservedEpisode? = null
    private var notifications: DriveAlert? = null
    private val demoAlert by lazy { DriveAlert(context) }

    init {
        scope.launch(Dispatchers.IO) {
            for (episode in logWrites) {
                try {
                    database.episodes().save(episode)
                } catch (_: android.database.sqlite.SQLiteException) {
                    _logError.value = true
                }
            }
        }
    }

    fun live(address: CarAddress, alerts: DriveAlert) {
        begin(Source.LIVE)
        notifications = alerts
        val connection = CarClient(address)
        client = connection
        streamJob = scope.launch {
            while (isActive) {
                try {
                    connection.stream { signal ->
                        withContext(Dispatchers.Main.immediate) {
                            val now = SystemClock.elapsedRealtime()
                            val tracker = checkNotNull(link)
                            // Observe expiry before processing an event that arrived after the deadline.
                            if (tracker.remainingMs(now) == 0L) publish(tracker.expire(now), now)
                            val next = when (signal) {
                                is StreamSignal.State -> tracker.state(signal.frame, now)
                                StreamSignal.Heartbeat -> tracker.heartbeat(now)
                                StreamSignal.Error -> tracker.error(now)
                            }
                            publish(next, now, signal is StreamSignal.State)
                            armWatchdog()
                        }
                    }
                } catch (_: IOException) {
                    // A reconnect does not reset the silence timer or the sequence check.
                }
                delay(400)
            }
        }
    }

    fun replay(asset: String) {
        if (_mode.value == Source.LIVE) return
        begin(Source.REPLAY)
        _placeholder.value = asset.startsWith("PLACEHOLDER")
        notifications = demoAlert
        streamJob = scope.launch {
            try {
                val frames = withContext(Dispatchers.IO) {
                    context.assets.open("replays/$asset").bufferedReader().useLines { lines ->
                        lines.filter(String::isNotBlank).map(Protocol::replay).toList()
                    }
                }
                if (frames.isEmpty()) throw ProtocolError("Empty replay")
                val start = SystemClock.elapsedRealtime()
                var previous = 0L
                for (item in frames) {
                    if (item.timeMs < previous) throw ProtocolError("Replay time went backwards")
                    delay((item.timeMs - (SystemClock.elapsedRealtime() - start)).coerceAtLeast(0))
                    val now = SystemClock.elapsedRealtime()
                    val tracker = checkNotNull(link)
                    publish(tracker.state(item.frame, now), now, true)
                    armWatchdog()
                    previous = item.timeMs
                }
                delay(1_500)
                if (_mode.value == Source.REPLAY) stop()
            } catch (_: IOException) {
                val now = SystemClock.elapsedRealtime()
                link?.let { publish(it.error(now), now) }
                watchdog?.cancel()
            }
        }
    }

    fun stopLive(alerts: DriveAlert) {
        if (_mode.value == Source.LIVE && notifications === alerts) stop()
    }

    fun stopReplay() {
        if (_mode.value == Source.REPLAY) stop()
    }

    private fun stop() {
        streamJob?.cancel()
        streamJob = null
        watchdog?.cancel()
        settingsJob?.cancel()
        client = null
        link = null
        _settings.value = null
        publish(null, SystemClock.elapsedRealtime())
        notifications = null
        _mode.value = null
        _placeholder.value = false
    }

    fun requestSide(side: Side) {
        val connection = client ?: return
        if (settingsJob?.isActive == true) return
        _settings.value = "Sending request..."
        settingsJob = scope.launch {
            _settings.value = try {
                val reply = connection.settings(side)
                val decision = if (reply.accepted) "Accepted" else "Refused"
                if (reply.reason.isBlank()) decision else "$decision. ${reply.reason}"
            } catch (error: ProtocolError) {
                "Settings error. ${error.message}"
            } catch (_: IOException) {
                "No settings reply from the car."
            }
        }
    }

    private fun begin(source: Source) {
        stop()
        val now = SystemClock.elapsedRealtime()
        val tracker = StateLink(now, source)
        link = tracker
        _mode.value = source
        publish(tracker.view, now)
        armWatchdog()
    }

    private fun armWatchdog() {
        watchdog?.cancel()
        val tracker = checkNotNull(link)
        watchdog = scope.launch {
            delay(tracker.remainingMs(SystemClock.elapsedRealtime()))
            val now = SystemClock.elapsedRealtime()
            publish(tracker.expire(now), now)
        }
    }

    private fun publish(next: DriveView?, now: Long, fromStateEvent: Boolean = false) {
        _view.value = next
        val siren = next?.frame?.takeIf { it.warning == Warning.SIREN }
        val old = activeEpisode
        if (old != null && (siren == null || old.bootId != siren.bootId || old.source != siren.source)) {
            // A broken link gives no evidence that the siren lasted past the last verified frame.
            if (fromStateEvent && next?.link == Link.STATE && next.frame?.bootId == old.bootId) {
                save(old, now)
            }
            activeEpisode = null
        }
        if (siren == null) {
            notifications?.end()
            return
        }
        val episode = activeEpisode
        activeEpisode = when {
            episode == null -> ObservedEpisode(
                UUID.randomUUID().toString(), System.currentTimeMillis(), now, siren.bootId,
                siren.source, siren.pattern,
            )
            episode.pattern == Pattern.none -> episode.copy(pattern = siren.pattern)
            else -> episode
        }
        if (fromStateEvent) save(checkNotNull(activeEpisode), now)
        notifications?.siren(siren, postNotification = _mode.value == Source.LIVE)
    }

    private fun save(episode: ObservedEpisode, now: Long) {
        logWrites.trySend(
            DriveDatabase.Episode(
                episode.id, episode.startedMs, now - episode.startedElapsedMs,
                episode.pattern.name, episode.source.name,
            ),
        )
    }

    private data class ObservedEpisode(
        val id: String,
        val startedMs: Long,
        val startedElapsedMs: Long,
        val bootId: String,
        val source: Source,
        val pattern: Pattern,
    )
}
