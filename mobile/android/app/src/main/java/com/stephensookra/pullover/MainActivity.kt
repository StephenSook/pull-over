package com.stephensookra.pullover

import android.Manifest
import android.app.NotificationManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import java.text.DateFormat
import java.util.Date
import java.util.Locale

private val Background = Color(0xFF101416)
private val Panel = Color(0xFF1B2327)
private val Mist = Color(0xFFBAC7CC)
private val Mint = Color(0xFF9CE2C8)
private val Amber = Color(0xFFFFDB82)
private val SignalRed = Color(0xFF381514)
private val SignalWhite = Color(0xFFFFEAE5)
private val Palette = darkColorScheme(
    primary = Mint, onPrimary = Color(0xFF002118), background = Background,
    surface = Panel, onSurface = Color(0xFFF0F5F6), onSurfaceVariant = Mist, error = Amber,
)

class MainActivity : ComponentActivity() {
    private val drive get() = (application as PullOverApp).drive

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val prefs = getSharedPreferences("pairing", MODE_PRIVATE)
        setContent {
            MaterialTheme(colorScheme = Palette) {
                AppScreen(
                    drive = drive,
                    savedAddress = prefs.getString("address", "").orEmpty(),
                    startDrive = { address ->
                        DriveService.start(this, address)
                        prefs.edit().putString("address", address.url).apply()
                    },
                    endDrive = {
                        stopService(Intent(this, DriveService::class.java))
                        drive.stopReplay()
                    },
                )
            }
        }
    }

    override fun onStop() {
        if (!isChangingConfigurations) drive.stopReplay()
        super.onStop()
    }
}

class AlertActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON,
            )
        }
        enableEdgeToEdge()
        val drive = (application as PullOverApp).drive
        setContent {
            MaterialTheme(colorScheme = Palette) {
                val view by drive.view.collectAsStateWithLifecycle()
                val siren = view?.frame?.takeIf { it.warning == Warning.SIREN }
                LaunchedEffect(siren != null) { if (siren == null) finish() }
                if (siren != null) {
                    SirenScreen(siren, onLeave = { finish() })
                } else {
                    Surface(color = Background, modifier = Modifier.fillMaxSize()) {}
                }
            }
        }
    }
}

private enum class Screen { Drive, Log, Settings, Scan }

@Composable
private fun AppScreen(
    drive: DriveSession,
    savedAddress: String,
    startDrive: (CarAddress) -> Unit,
    endDrive: () -> Unit,
) {
    val context = LocalContext.current
    val view by drive.view.collectAsStateWithLifecycle()
    val mode by drive.mode.collectAsStateWithLifecycle()
    val placeholder by drive.placeholder.collectAsStateWithLifecycle()
    var screen by rememberSaveable { mutableStateOf(Screen.Drive) }
    var address by rememberSaveable { mutableStateOf(savedAddress) }
    var qrCode by rememberSaveable { mutableStateOf<String?>(null) }
    var error by rememberSaveable { mutableStateOf<String?>(null) }
    val replays = remember {
        context.assets.list("replays").orEmpty().filter { it.endsWith(".jsonl") }.sorted()
    }

    fun start(value: CarAddress) {
        error = runCatching { startDrive(value) }.exceptionOrNull()?.let {
            "Could not start the drive. Open Pull Over and try again."
        }
    }

    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        runCatching { CarAddress.parse(address) }.onSuccess(::start)
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) screen = Screen.Scan else error = "Camera access denied. Enter the car address below."
    }
    val siren = view?.frame?.takeIf { it.warning == Warning.SIREN }
    BackHandler(screen != Screen.Drive && siren == null) { screen = Screen.Drive }
    if (siren != null) {
        SirenScreen(siren, endDrive, if (mode == Source.REPLAY) "End demo" else "End drive", placeholder)
        return
    }

    Surface(color = Background, modifier = Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().safeDrawingPadding()) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Pull Over", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                val source = view?.source
                if (source != null && source != Source.LIVE) SourceBadge(source, placeholder)
            }
            HorizontalDivider(color = Panel)
            if (screen == Screen.Scan) {
                Column(Modifier.weight(1f).padding(24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Heading("Scan the dash QR")
                    QrScanner(
                        onCode = { pairing ->
                            address = pairing.address.url
                            qrCode = pairing.code
                            error = null
                            screen = Screen.Drive
                        },
                        onError = { error = it },
                    )
                    error?.let { Message(it, isError = true) }
                    OutlinedButton(onClick = { screen = Screen.Drive }) { Text("Enter address") }
                }
                return@Column
            }

            Box(Modifier.weight(1f)) {
                when (screen) {
                    Screen.Drive -> Page {
                        if (view != null) {
                            LivePanel(checkNotNull(view))
                            OutlinedButton(onClick = endDrive) {
                                Text(if (mode == Source.REPLAY) "End demo" else "End drive")
                            }
                        } else {
                            Heading("Pair with the car")
                            Text("Use the QR on the dash or enter the car address.", color = Mist)
                            OutlinedButton(onClick = {
                                error = null
                                if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                                    PackageManager.PERMISSION_GRANTED
                                ) screen = Screen.Scan else camera.launch(Manifest.permission.CAMERA)
                            }) { Text("Scan dash QR") }
                            OutlinedTextField(
                                value = address,
                                onValueChange = {
                                    address = it
                                    qrCode = null
                                    error = null
                                },
                                singleLine = true,
                                label = { Text("Car address") },
                                placeholder = { Text("http://192.168.1.10:8080") },
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            qrCode?.let { Text("Dash code $it", color = Mist) }
                            error?.let { Message(it, isError = true) }
                            Button(onClick = {
                                val result = runCatching { CarAddress.parse(address) }
                                result.onSuccess { value ->
                                    address = value.url
                                    error = null
                                    if (Build.VERSION.SDK_INT >= 33 &&
                                        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
                                        PackageManager.PERMISSION_GRANTED
                                    ) notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                                    else start(value)
                                }.onFailure { error = it.message }
                            }) { Text("Start drive") }
                            if (replays.isNotEmpty()) {
                                Spacer(Modifier.height(12.dp))
                                HorizontalDivider(color = Panel)
                                Heading("Demo drive")
                                for (asset in replays) {
                                    val name = if (asset.startsWith("PLACEHOLDER")) {
                                        "Play placeholder replay"
                                    } else {
                                        "Play ${asset.removeSuffix(".jsonl")}"
                                    }
                                    OutlinedButton(onClick = { drive.replay(asset) }) { Text(name) }
                                }
                            }
                        }
                    }
                    Screen.Log -> DriveLog(drive)
                    Screen.Settings -> SettingsScreen(drive, mode, view)
                    Screen.Scan -> Unit
                }
            }
            HorizontalDivider(color = Panel)
            FlowRow(
                Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.SpaceEvenly,
            ) {
                for (tab in listOf(Screen.Drive, Screen.Log, Screen.Settings)) {
                    val label = if (tab == Screen.Log) "Drive log" else tab.name
                    if (screen == tab) {
                        Button(onClick = { screen = tab }) { Text(label) }
                    } else {
                        TextButton(onClick = { screen = tab }) { Text(label) }
                    }
                }
            }
        }
    }
}

@Composable
private fun Page(content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
        content = content,
    )
}

@Composable
private fun Heading(text: String) {
    Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
}

@Composable
private fun Message(text: String, isError: Boolean = false) {
    Text(
        text, Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        color = if (isError) Amber else MaterialTheme.colorScheme.onSurface,
    )
}

@Composable
private fun SourceBadge(source: Source, placeholder: Boolean = false) {
    Text(
        if (placeholder) "PLACEHOLDER ${source.name}" else source.name,
        color = Amber, fontWeight = FontWeight.Bold, modifier = Modifier.padding(6.dp),
    )
}

@Composable
private fun LivePanel(view: DriveView) {
    val frame = view.frame
    val title = when (view.link) {
        Link.CONNECTING -> "CONNECTING"
        Link.LOST -> "LINK LOST"
        Link.ERROR -> "LINK ERROR"
        Link.STATE -> when (checkNotNull(frame).warning) {
            Warning.NO_SOUND -> "NO SOUND"
            else -> frame.warning.name
        }
    }
    val detail = when (view.link) {
        Link.CONNECTING -> "Waiting for the car."
        Link.LOST -> "No recent state from the car."
        Link.ERROR -> "The car sent data this app cannot use."
        Link.STATE -> null
    }
    Column(
        Modifier.fillMaxWidth().background(Panel, MaterialTheme.shapes.large).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            title, Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite },
            color = if (view.link == Link.LOST) Mist else MaterialTheme.colorScheme.onSurface,
            style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold,
        )
        detail?.let { Text(it, color = Mist) }
        frame?.let { FrameDetails(it) }
    }
}

@Composable
private fun FrameDetails(frame: StateFrame, color: Color = Mist) {
    val ref = when (frame.reference) {
        Reference.OK -> "Stereo reference OK"
        Reference.LOST -> "Stereo reference lost. Using the microphone."
        Reference.NONE -> "No stereo reference"
    }
    val ai = when (frame.ai) {
        Ai.ON -> "AI check on"
        Ai.OFF -> "AI check off"
        Ai.OFFLINE -> "AI check offline, warnings still work"
    }
    Text("Audio age ${frame.ageMs} ms", color = color)
    if (frame.trend != Trend.unknown) Text("Trend ${frame.trend.name}", color = color)
    Text(ref, color = color)
    Text(ai, color = color)
}

@Composable
private fun SirenScreen(
    frame: StateFrame,
    onLeave: () -> Unit,
    leaveLabel: String = "Close alert",
    placeholder: Boolean = false,
) {
    Surface(color = SignalRed, contentColor = SignalWhite, modifier = Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxSize().safeDrawingPadding(), contentAlignment = Alignment.Center) {
            Column(
                Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (frame.source != Source.LIVE) SourceBadge(frame.source, placeholder)
                Text(
                    "SIREN",
                    Modifier.semantics { heading(); liveRegion = LiveRegionMode.Assertive },
                    style = MaterialTheme.typography.displayMedium, fontWeight = FontWeight.Black,
                )
                Text(
                    if (frame.side == Side.right) "\u2192" else "\u2190",
                    Modifier.clearAndSetSemantics {},
                    fontSize = 92.sp, lineHeight = 112.sp, fontWeight = FontWeight.Bold,
                )
                Text(
                    if (frame.side == Side.right) "Pull over right" else "Pull over left",
                    textAlign = TextAlign.Center,
                    style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold,
                )
                Text("When safe", color = SignalWhite)
                FrameDetails(frame, SignalWhite)
                TextButton(onClick = onLeave) { Text(leaveLabel, color = SignalWhite) }
            }
        }
    }
}

@Composable
private fun DriveLog(drive: DriveSession) {
    val flow = remember(drive) { drive.episodes }
    val episodes by flow.collectAsStateWithLifecycle(initialValue = emptyList())
    val logError by drive.logError.collectAsStateWithLifecycle()
    val format = remember { DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT) }
    LazyColumn(
        Modifier.fillMaxSize().padding(horizontal = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Spacer(Modifier.height(12.dp))
            Heading("Drive log")
        }
        if (logError) item { Message("A drive log entry could not be saved.", isError = true) }
        if (episodes.isEmpty()) item { Text("No siren episodes yet.", color = Mist) }
        items(episodes, key = { it.id }) { episode ->
            Column(
                Modifier.fillMaxWidth().background(Panel, MaterialTheme.shapes.large).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                val pattern = if (episode.pattern == Pattern.none.name) "Pattern unknown"
                else episode.pattern.replaceFirstChar { it.uppercase() }
                Text(pattern, style = MaterialTheme.typography.titleMedium)
                Text(format.format(Date(episode.startedMs)), color = Mist)
                val seconds = String.format(Locale.getDefault(), "%.1f", episode.durationMs / 1_000.0)
                Text("$seconds s observed", color = Mist)
                Text(episode.source, color = if (episode.source == Source.LIVE.name) Mist else Amber)
            }
        }
    }
}

@Composable
private fun SettingsScreen(drive: DriveSession, mode: Source?, view: DriveView?) {
    val reply by drive.settings.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val notificationManager = context.getSystemService(NotificationManager::class.java)
    Page {
        Heading("Settings")
        Text("Pull-over side", style = MaterialTheme.typography.titleMedium)
        view?.frame?.let { Text("Car reports ${it.side.name}.", color = Mist) }
        if (mode != Source.LIVE) Text("Start a drive to send a request to the car.", color = Mist)
        for (side in Side.entries) {
            OutlinedButton(
                onClick = { drive.requestSide(side) },
                enabled = mode == Source.LIVE && reply != "Sending request...",
            ) { Text("Request ${side.name}") }
        }
        reply?.let { Message(it) }
        if (Build.VERSION.SDK_INT >= 34) {
            OutlinedButton(onClick = {
                val intent = Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT)
                    .setData(Uri.fromParts("package", context.packageName, null))
                context.startActivity(intent)
            }) { Text("Full-screen alert access") }
        }
        OutlinedButton(onClick = {
            context.startActivity(
                Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName),
            )
        }) { Text("Notification settings") }
        if (!notificationManager.areNotificationsEnabled()) {
            Text("Notifications are off. The app still shows alerts on screen.", color = Mist)
        }
    }
}
