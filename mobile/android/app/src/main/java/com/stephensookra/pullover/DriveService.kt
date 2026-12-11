package com.stephensookra.pullover

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.VibrationAttributes
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

class DriveService : Service() {
    private val drive get() = (application as PullOverApp).drive
    private val alert by lazy { DriveAlert(this) }
    private val driveWakeLock by lazy {
        getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PullOver:drive")
    }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var watching = false

    override fun onBind(intent: Intent?): IBinder? = null

    @SuppressLint("WakelockTimeout") // The user ends the drive; onDestroy releases the lock.
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        val address = intent?.getStringExtra(ADDRESS)?.let {
            runCatching { CarAddress.parse(it) }.getOrNull()
        }
        if (address == null) {
            stopSelf()
            return START_NOT_STICKY
        }

        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(DRIVE_CHANNEL, "Drive connection", NotificationManager.IMPORTANCE_LOW),
        )
        val ongoing = ongoing(NotificationWords("CONNECTING", "Looking for the car.", null))
        val serviceType = if (Build.VERSION.SDK_INT >= 29) {
            ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
        } else {
            0
        }
        ServiceCompat.startForeground(this, DRIVE_NOTIFICATION, ongoing, serviceType)
        if (!driveWakeLock.isHeld) driveWakeLock.acquire()
        // The pairing code stays in memory for this drive. It is never written to storage.
        val code = intent?.getStringExtra(CODE)?.takeIf(PairingQr::isCode)
        drive.live(address, code, alert)
        if (!watching) {
            watching = true
            // The ongoing notification names the state in words. It changes only when the state does.
            scope.launch {
                drive.view.map { it?.let(Presenter::notification) }.distinctUntilChanged().collect { words ->
                    if (words != null) manager.notify(DRIVE_NOTIFICATION, ongoing(words))
                }
            }
        }
        return START_NOT_STICKY
    }

    private fun ongoing(words: NotificationWords): Notification {
        val stopIntent = PendingIntent.getService(
            this, 2, Intent(this, DriveService::class.java).setAction(STOP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, DRIVE_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_pullover)
            .setColor(BRAND_INK)
            .setContentTitle(words.title)
            .setContentText(words.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(words.text))
            .setSubText(words.label)
            .setCategory(NotificationCompat.CATEGORY_NAVIGATION)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setContentIntent(openMain(this))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .addAction(0, "End drive", stopIntent)
            .build()
    }

    override fun onDestroy() {
        scope.cancel()
        drive.stopLive(alert)
        alert.end()
        if (driveWakeLock.isHeld) driveWakeLock.release()
        super.onDestroy()
    }

    companion object {
        private const val ADDRESS = "car_address"
        private const val CODE = "pairing_code"
        private const val STOP = "end_drive"
        private const val DRIVE_CHANNEL = "drive"
        private const val DRIVE_NOTIFICATION = 1
        private const val BRAND_INK = 0xFF0A1633.toInt()

        fun start(context: Context, address: CarAddress, code: String?) {
            ContextCompat.startForegroundService(
                context,
                Intent(context, DriveService::class.java).putExtra(ADDRESS, address.url).putExtra(CODE, code),
            )
        }
    }
}

private fun openMain(context: Context): PendingIntent = PendingIntent.getActivity(
    context, 0, Intent(context, MainActivity::class.java)
        .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
    PendingIntent.FLAG_IMMUTABLE,
)

class DriveAlert(private val context: Context) {
    private val manager = context.getSystemService(NotificationManager::class.java)
    @Suppress("DEPRECATION")
    private val vibrator = if (Build.VERSION.SDK_INT >= 31) {
        context.getSystemService(VibratorManager::class.java).defaultVibrator
    } else {
        context.getSystemService(Vibrator::class.java)
    }
    private data class AlertKey(val bootId: String, val source: Source)
    private var active: AlertKey? = null
    private var posted: Pair<Source, Side>? = null

    fun siren(frame: StateFrame, postNotification: Boolean) {
        val key = AlertKey(frame.bootId, frame.source)
        if (active != key) {
            if (active != null) end()
            active = key
            val wave = VibrationEffect.createWaveform(
                longArrayOf(0, 650, 220, 650, 450), intArrayOf(0, 255, 0, 255, 0), 0,
            )
            if (Build.VERSION.SDK_INT >= 33) {
                vibrator.vibrate(
                    wave, VibrationAttributes.createForUsage(VibrationAttributes.USAGE_ALARM),
                )
            } else {
                @Suppress("DEPRECATION")
                vibrator.vibrate(
                    wave, android.media.AudioAttributes.Builder()
                        .setUsage(android.media.AudioAttributes.USAGE_ALARM).build(),
                )
            }
        }
        if (!postNotification || posted == (frame.source to frame.side)) return
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) return

        manager.createNotificationChannel(
            NotificationChannel(ALERT_CHANNEL, "Siren alerts", NotificationManager.IMPORTANCE_HIGH)
                .apply { setSound(null, null) },
        )
        val alertIntent = PendingIntent.getActivity(
            context, 1, Intent(context, AlertActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        // A word and the one action, in the words of the dash. The phone is never the safety path.
        val sourceLabel = if (frame.source == Source.LIVE) "" else "${frame.source.name} | "
        val text = "${Presenter.action(frame.side)}. ${Presenter.WATCH_THE_DASH}."
        val notification = NotificationCompat.Builder(context, ALERT_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_pullover)
            .setColor(ALERT_RED)
            .setContentTitle("${sourceLabel}SIREN")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(Notification.CATEGORY_ALARM)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setContentIntent(alertIntent)
            .setOnlyAlertOnce(posted != null)
            .setOngoing(true)
        if (Build.VERSION.SDK_INT < 34 || manager.canUseFullScreenIntent()) {
            notification.setFullScreenIntent(alertIntent, true)
        }
        manager.notify(ALERT_NOTIFICATION, notification.build())
        posted = frame.source to frame.side
    }

    fun end() {
        if (active != null) vibrator.cancel()
        if (posted != null) manager.cancel(ALERT_NOTIFICATION)
        posted = null
        active = null
    }

    companion object {
        private const val ALERT_CHANNEL = "siren"
        private const val ALERT_NOTIFICATION = 2
        private const val ALERT_RED = 0xFFA80018.toInt()
    }
}
