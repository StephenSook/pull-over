package com.stephensookra.pullover

import android.app.Activity
import android.app.Application
import android.content.Context
import android.os.Bundle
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

    override fun onCreate() {
        super.onCreate()
        // The session knows when one of the app's own screens is showing the state.
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            override fun onActivityStarted(activity: Activity) = drive.screenShown()
            override fun onActivityStopped(activity: Activity) = drive.screenHidden()
            override fun onActivityCreated(activity: Activity, state: Bundle?) = Unit
            override fun onActivityResumed(activity: Activity) = Unit
            override fun onActivityPaused(activity: Activity) = Unit
            override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit
            override fun onActivityDestroyed(activity: Activity) = Unit
        })
    }
}

enum class SettingsOutcome { SENDING, ACCEPTED, REFUSED, ERROR, DENIED, NO_REPLY }

/** The car's answer to a settings request. A request is never a command; the answer is always shown. */
data class SettingsStatus(val outcome: SettingsOutcome, val detail: String = "")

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

    /** The car address a live drive is using. Null with no drive and in a demo. */
    private val _carAddress = MutableStateFlow<String?>(null)
    val carAddress = _carAddress.asStateFlow()

    /** True while a live drive holds a pairing code. Settings requests need it; reading does not. */
    private val _paired = MutableStateFlow(false)
    val paired = _paired.asStateFlow()
    // True while the replay on screen was recorded from a run with the song mixed in software.
    private val _recordedMixed = MutableStateFlow(false)
    val recordedMixed = _recordedMixed.asStateFlow()
    // What the link remembers besides the view: silence start and any state shown only with its age.
    private val _memory = MutableStateFlow(LinkMemory(0))
    val memory = _memory.asStateFlow()
    private val _settings = MutableStateFlow<SettingsStatus?>(null)
    val settings = _settings.asStateFlow()
    private var streamJob: Job? = null
    private var watchdog: Job? = null
    private var settingsJob: Job? = null
    private var client: CarClient? = null
    private var link: StateLink? = null
    private var activeEpisode: ObservedEpisode? = null
    private var notifications: DriveAlert? = null
    // How many of the app's own screens are on show. While one is, it shows the siren itself.
    private var screens = 0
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

    fun live(address: CarAddress, code: String?, alerts: DriveAlert) {
        begin(Source.LIVE)
        _carAddress.value = address.url
        notifications = alerts
        val connection = CarClient(address, code)
        _paired.value = connection.paired
        client = connection
        streamJob = scope.launch {
            val retry = RetryWait()
            while (isActive) {
                try {
                    val tracker = checkNotNull(link)
                    connection.follow(tracker) { signal ->
                        withContext(Dispatchers.Main.immediate) {
                            val now = SystemClock.elapsedRealtime()
                            // Observe expiry before processing an event that arrived after the deadline.
                            if (tracker.remainingMs(now) == 0L) publish(tracker.expire(now), now)
                            val next = tracker.signal(signal, now)
                            retry.seen(signal, next.link, now)
                            publish(next, now, signal is StreamSignal.State)
                            armWatchdog()
                        }
                    }
                } catch (_: IOException) {
                    // A failed connection or a failed read ends the stream like any other end: the
                    // wait below grows. A reconnect does not reset the silence timer or the sequence check.
                }
                // The stream is closed. A heartbeat alone no longer confirms the last state, and
                // only a valid frame on the next stream may clear LINK ERROR.
                val failed = link?.refusesStream ?: true
                link?.let { tracker ->
                    val now = SystemClock.elapsedRealtime()
                    publish(tracker.closed(now), now)
                    armWatchdog()
                }
                // Wait before connecting again, longer after repeated failures.
                delay(retry.ended(failed))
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
                    _recordedMixed.value = item.recorded == Source.MIXED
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
        _carAddress.value = null
        _paired.value = false
        _placeholder.value = false
        _recordedMixed.value = false
    }

    fun screenShown() {
        screens += 1
    }

    fun screenHidden() {
        screens = (screens - 1).coerceAtLeast(0)
    }

    fun requestSide(side: Side) {
        val connection = client ?: return
        if (settingsJob?.isActive == true) return
        _settings.value = SettingsStatus(SettingsOutcome.SENDING)
        settingsJob = scope.launch {
            _settings.value = try {
                val reply = connection.settings(side)
                SettingsStatus(
                    if (reply.accepted) SettingsOutcome.ACCEPTED else SettingsOutcome.REFUSED, reply.reason.trim(),
                )
            } catch (error: SettingsDenied) {
                SettingsStatus(SettingsOutcome.DENIED, error.message.orEmpty())
            } catch (error: ProtocolError) {
                SettingsStatus(SettingsOutcome.ERROR, error.message.orEmpty())
            } catch (_: IOException) {
                SettingsStatus(SettingsOutcome.NO_REPLY)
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
        // Memory first, so a screen never pairs a new view with the memory of the old one.
        _memory.value = link?.memory ?: LinkMemory(now)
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
                // The log keeps every label the screen showed, PLACEHOLDER included.
                Presenter.logSource(siren.source, _placeholder.value, _recordedMixed.value),
            )
            episode.pattern == Pattern.none -> episode.copy(pattern = siren.pattern)
            else -> episode
        }
        if (fromStateEvent) save(checkNotNull(activeEpisode), now)
        // While one of the app's own screens is up it shows the siren itself, and a banner would
        // cover the alert. The vibration starts either way, and the ongoing notification names the state.
        notifications?.siren(siren, postNotification = _mode.value == Source.LIVE && screens == 0)
    }

    private fun save(episode: ObservedEpisode, now: Long) {
        logWrites.trySend(
            DriveDatabase.Episode(
                episode.id, episode.startedMs, now - episode.startedElapsedMs,
                episode.pattern.name, episode.label,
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
        /** What the drive log shows as the source. */
        val label: String,
    )
}
