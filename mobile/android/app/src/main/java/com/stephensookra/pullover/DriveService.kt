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

class DriveService : Service() {
    private val drive get() = (application as PullOverApp).drive
    private val alert by lazy { DriveAlert(this) }
    private val driveWakeLock by lazy {
        getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PullOver:drive")
    }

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
        val stopIntent = PendingIntent.getService(
            this, 2, Intent(this, DriveService::class.java).setAction(STOP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val ongoing = NotificationCompat.Builder(this, DRIVE_CHANNEL)
            .setSmallIcon(R.drawable.ic_pullover)
            .setContentTitle("Pull Over drive active")
            .setContentText("Monitoring the car link")
            .setContentIntent(openMain(this))
            .setOngoing(true)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .addAction(0, "End drive", stopIntent)
            .build()
        val serviceType = if (Build.VERSION.SDK_INT >= 29) {
            ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
        } else {
            0
        }
        ServiceCompat.startForeground(this, DRIVE_NOTIFICATION, ongoing, serviceType)
        if (!driveWakeLock.isHeld) driveWakeLock.acquire()
        drive.live(address, alert)
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        drive.stopLive(alert)
        alert.end()
        if (driveWakeLock.isHeld) driveWakeLock.release()
        super.onDestroy()
    }

    companion object {
        private const val ADDRESS = "car_address"
        private const val STOP = "end_drive"
        private const val DRIVE_CHANNEL = "drive"
        private const val DRIVE_NOTIFICATION = 1

        fun start(context: Context, address: CarAddress) {
            ContextCompat.startForegroundService(
                context, Intent(context, DriveService::class.java).putExtra(ADDRESS, address.url),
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
        val sourceLabel = if (frame.source == Source.LIVE) "" else "${frame.source.name} | "
        val notification = NotificationCompat.Builder(context, ALERT_CHANNEL)
            .setSmallIcon(R.drawable.ic_pullover)
            .setContentTitle("${sourceLabel}Siren detected")
            .setContentText("Pull over ${frame.side.name} when safe")
            .setStyle(NotificationCompat.BigTextStyle().bigText("Pull over ${frame.side.name} when safe"))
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
    }
}
