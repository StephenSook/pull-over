package com.stephensookra.pullover

import android.Manifest
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.core.content.ContextCompat
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay

/**
 * The pairing screen's text, kept in memory while the screen exists. It survives a screen turn
 * and is gone when the app's process ends. It is never put in saved state: the pairing code is
 * a secret and must not outlive the process.
 */
/** What Start drive asked for: the car and the code as they were at the tap. */
data class StartRequest(val car: CarAddress, val code: String?)

class PairingModel : ViewModel() {
    var draft by mutableStateOf(PairingDraft())

    /** False until the first screen has put the saved car address in the draft. */
    var started = false

    /** A pairing link was read. Set until the screen has shown its question or its refusal. */
    var opened by mutableStateOf<OpenedLink?>(null)

    // What Start drive asked for while Android's notification permission question is up.
    private var heldStart: StartRequest? = null

    /** Start drive was tapped, and Android asks for the notification permission before the drive starts. */
    fun holdStart(car: CarAddress, code: String?) {
        heldStart = StartRequest(car, code)
    }

    /**
     * The permission answer came. Gives what was tapped, once. Null when the process died while the
     * question was up: this memory is new and the draft holds the address of the last drive, not
     * the one that was tapped. Nothing starts then, and the person taps Start drive again.
     */
    fun takeStart(): StartRequest? = heldStart.also { heldStart = null }

    /** The link screen read a pairing link. It becomes a proposal, as a scan does. */
    fun open(link: ReadLink) {
        val result = draft.opened(link)
        draft = result.draft
        opened = result
    }
}

class MainActivity : ComponentActivity() {
    private val drive get() = (application as PullOverApp).drive
    private val pairing by lazy { ViewModelProvider(this)[PairingModel::class.java] }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val prefs = getSharedPreferences("pairing", MODE_PRIVATE)
        if (!pairing.started) {
            pairing.started = true
            val saved = PairingDraft(prefs.getString("address", "").orEmpty())
            // A scanned address waits in the draft as a proposal. Only the person's press puts it in use.
            pairing.draft = debugScan()?.let(saved::scanned) ?: saved
        }
        setContent {
            PullOverTheme {
                AppScreen(
                    drive = drive,
                    pairing = pairing,
                    startDrive = { address, code ->
                        DriveService.start(this, address, code)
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

    /**
     * A pairing link tapped or scanned outside the app goes to PairLinkActivity, which leaves what
     * it read in memory and brings this screen up. This screen takes it here, once. No intent of
     * this screen ever carries a link.
     */
    override fun onResume() {
        super.onResume()
        takeLink()
    }

    /** The app was already on screen when the link came. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        takeLink()
    }

    private fun takeLink() {
        (application as PullOverApp).links.take()?.let(pairing::open)
    }

    override fun onStop() {
        if (!isChangingConfigurations) drive.stopReplay()
        super.onStop()
    }

    /**
     * Debug builds only: `am start ... --es debug_scan "<QR text>"` stands in for the camera, so
     * the scanned-address screen can be checked without a dash. It goes through the same parser
     * and makes the same proposal as a real scan. A release build ignores the extra.
     */
    private fun debugScan(): PairingQr? {
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0) return null
        val raw = intent?.getStringExtra("debug_scan") ?: return null
        return runCatching { PairingQr.parse(raw) }.getOrNull()
    }
}

/** The siren alert over the lock screen. It shows the same warning screen as the app. */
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
            PullOverTheme {
                val view by drive.view.collectAsStateWithLifecycle()
                val siren = view?.takeIf { it.frame?.warning == Warning.SIREN }
                LaunchedEffect(siren != null) { if (siren == null) finish() }
                SystemBarIcons(dark = false)
                if (siren != null) {
                    KeepScreenOn()
                    val screen = rememberScreen(drive, siren)
                    WarningScreen(screen, night = isSystemInDarkTheme()) { palette ->
                        AlertControls(palette, "Close alert", onLeave = { finish() })
                    }
                } else {
                    Box(Modifier.fillMaxSize().background(StatePalette.AlertRed))
                }
            }
        }
    }
}

enum class Tab { Drive, Log, Settings }

/** The words and shapes for the current view. Ages on screen tick on while the view stays the same. */
@Composable
private fun rememberScreen(drive: DriveSession, view: DriveView): ScreenView {
    val memory by drive.memory.collectAsStateWithLifecycle()
    val placeholder by drive.placeholder.collectAsStateWithLifecycle()
    val recordedMixed by drive.recordedMixed.collectAsStateWithLifecycle()
    val recording by drive.recording.collectAsStateWithLifecycle()
    var tick by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(250)
            tick = SystemClock.elapsedRealtime()
        }
    }
    // A new view is drawn with the clock of that moment, never with the last tick.
    val now = remember(view, memory, tick) { SystemClock.elapsedRealtime() }
    return Presenter.screen(view, memory, now, placeholder, recordedMixed, recording)
}

/** The one control on the alert, with the line every in-car screen carries. Nothing here needs a tap. */
@Composable
private fun AlertControls(palette: StatePalette, leaveLabel: String, onLeave: () -> Unit) {
    Column(
        Modifier.fillMaxWidth().padding(horizontal = Space.page).padding(top = Space.s8, bottom = Space.s12),
        verticalArrangement = Arrangement.spacedBy(Space.s8),
    ) {
        StateButton(leaveLabel, palette, onLeave, Modifier.fillMaxWidth())
        PrototypeLine(palette)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppScreen(
    drive: DriveSession,
    pairing: PairingModel,
    startDrive: (CarAddress, String?) -> Unit,
    endDrive: () -> Unit,
) {
    val context = LocalContext.current
    val brand = LocalBrand.current
    val view by drive.view.collectAsStateWithLifecycle()
    val mode by drive.mode.collectAsStateWithLifecycle()
    var tab by rememberSaveable { mutableStateOf(Tab.Drive) }
    var scanning by rememberSaveable { mutableStateOf(false) }
    var showDetails by rememberSaveable { mutableStateOf(false) }
    val carAddress by drive.carAddress.collectAsStateWithLifecycle()
    // Held in memory, not in saved state: the draft can hold the pairing code.
    var draft by pairing::draft
    var error by rememberSaveable { mutableStateOf<String?>(null) }
    val replays = remember {
        context.assets.list("replays").orEmpty().filter { it.endsWith(".jsonl") }.sorted()
    }

    fun start(request: StartRequest) {
        error = runCatching { startDrive(request.car, request.code) }.exceptionOrNull()?.let {
            "Could not start the drive. Open Pull Over and try again."
        }
    }

    // A pairing link opened the app: go to the pairing screen, where its question or its refusal shows.
    // During a drive the warning screen stays; the question waits for the pairing screen.
    val opened = pairing.opened
    LaunchedEffect(opened) {
        if (opened != null) {
            scanning = false
            tab = Tab.Drive
            error = opened.refused
            pairing.opened = null
        }
    }

    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        pairing.takeStart()?.let(::start)
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) scanning = true else error = "Camera access denied. Enter the car address below."
    }

    val current = view
    val leaveLabel = if (mode == Source.REPLAY) "End demo" else "End drive"
    val isSiren = current?.frame?.warning == Warning.SIREN
    BackHandler(!isSiren && (scanning || tab != Tab.Drive)) {
        if (scanning) scanning = false else tab = Tab.Drive
    }

    // The siren alert takes the whole screen on every tab. The change is a cut.
    if (current != null && isSiren) {
        KeepScreenOn()
        SystemBarIcons(dark = false)
        val screen = rememberScreen(drive, current)
        WarningScreen(screen, night = brand.dark) { palette -> AlertControls(palette, leaveLabel, endDrive) }
        return
    }

    // The drive: the warning screen, full screen, in state colours. Controls sit at the bottom
    // and are for a parked car.
    if (current != null && tab == Tab.Drive) {
        KeepScreenOn()
        val screen = rememberScreen(drive, current)
        val palette = StatePalette.of(screen.tone, brand.dark)
        // The car address in use is listed with the facts of a live drive. Settings shows it too.
        val facts = if (screen.details.isEmpty()) screen.details
        else screen.details + listOfNotNull(carAddress?.let { Fact("Car address", it) })
        SystemBarIcons(dark = palette.lightGround)
        WarningScreen(screen, night = brand.dark) { colors ->
            Column(
                Modifier.fillMaxWidth().padding(horizontal = Space.page).padding(top = Space.s8),
                verticalArrangement = Arrangement.spacedBy(Space.s8),
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(Space.s12)) {
                    StateButton(leaveLabel, colors, endDrive, Modifier.weight(1f))
                    if (facts.isNotEmpty()) {
                        StateButton("Details", colors, { showDetails = true }, Modifier.weight(1f))
                    }
                }
                PrototypeLine(colors)
            }
            NavBar(tab, { tab = it }, NavColors.of(colors), Modifier.padding(top = Space.s4))
        }
        if (showDetails && facts.isNotEmpty()) {
            ModalBottomSheet(
                onDismissRequest = { showDetails = false },
                containerColor = palette.ground, contentColor = palette.text,
            ) {
                Column(
                    Modifier.fillMaxWidth().verticalScroll(rememberScrollState())
                        .padding(horizontal = Space.page).padding(bottom = Space.s24),
                    verticalArrangement = Arrangement.spacedBy(Space.s8),
                ) {
                    BasicText("DETAILS", Modifier.semantics { heading() }, style = Type.DisplayS.copy(color = palette.text))
                    BasicText("Raw facts from the car.", style = Type.Small.copy(color = palette.muted))
                    for (fact in facts) {
                        Row(
                            Modifier.fillMaxWidth().semantics(mergeDescendants = true) {},
                            horizontalArrangement = Arrangement.spacedBy(Space.s16),
                        ) {
                            BasicText(fact.name, Modifier.weight(0.4f), style = Type.Small.copy(color = palette.muted))
                            BasicText(fact.value, Modifier.weight(0.6f), style = Type.BodyStrong.copy(color = palette.text))
                        }
                    }
                }
            }
        }
        return
    }
    if (showDetails) showDetails = false

    // Every other screen is a brand screen.
    SystemBarIcons(dark = !brand.dark)
    Column(Modifier.fillMaxSize().background(brand.ground)) {
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when {
                scanning -> ScanScreen(
                    error = error,
                    onCode = { pairing ->
                        draft = draft.scanned(pairing)
                        error = null
                        scanning = false
                    },
                    onError = { error = it },
                    onTypeInstead = { scanning = false },
                )
                tab == Tab.Log -> DriveLogScreen(drive)
                tab == Tab.Settings -> SettingsScreen(drive, mode, current)
                else -> PairingScreen(
                    draft = draft,
                    onAddress = {
                        draft = draft.typed(it)
                        error = null
                    },
                    onCode = {
                        draft = draft.coded(it)
                        error = null
                    },
                    onUseScan = { shown ->
                        // Accept only the question this button was drawn with. If another link
                        // replaced it before the screen was drawn again, the tap changes nothing.
                        draft = draft.accepted(shown)
                        error = null
                    },
                    onIgnoreScan = { draft = draft.ignored() },
                    error = error,
                    replays = replays,
                    onScan = {
                        error = null
                        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                            PackageManager.PERMISSION_GRANTED
                        ) scanning = true else camera.launch(Manifest.permission.CAMERA)
                    },
                    onStart = {
                        runCatching { draft.car() }.onSuccess { value ->
                            val request = StartRequest(value, draft.code)
                            draft = draft.checked(value)
                            error = null
                            if (Build.VERSION.SDK_INT >= 33 &&
                                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
                                PackageManager.PERMISSION_GRANTED
                            ) {
                                pairing.holdStart(request.car, request.code)
                                notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                            } else start(request)
                        }.onFailure { error = it.message }
                    },
                    onReplay = { drive.replay(it) },
                )
            }
        }
        NavBar(
            tab, { scanning = false; tab = it }, NavColors.of(brand),
            Modifier.windowInsetsPadding(WindowInsets.navigationBars),
        )
    }
}
