package com.stephensookra.pullover

import android.app.NotificationManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.windowInsetsTopHeight
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import java.text.DateFormat
import java.util.Date

// The brand screens: pairing, scanning, the drive log and settings (DESIGN.md sections 1.1 to 7).
// They are for a parked car. The warning screen lives in WarningScreen.kt and uses none of this.

private val pagePadding = PaddingValues(start = Space.page, end = Space.page, top = Space.s24, bottom = Space.s32)

/** A scrolling page with the standard side padding, clear of the status bar, any cutout and the keyboard. */
@Composable
private fun Page(content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal))
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(pagePadding),
        verticalArrangement = Arrangement.spacedBy(Space.cardGap),
        content = content,
    )
}

@Composable
private fun PageHeading(text: String, lede: String? = null) {
    val brand = LocalBrand.current
    Column(verticalArrangement = Arrangement.spacedBy(Space.s8)) {
        Text(text.uppercase(), Modifier.semantics { heading() }, style = Type.DisplayM, color = brand.text)
        if (lede != null) Text(lede, style = Type.Lede, color = brand.text)
    }
}

@Composable
private fun CardHeading(text: String, modifier: Modifier = Modifier) {
    Text(text.uppercase(), modifier.semantics { heading() }, style = Type.CardHeading, color = LocalBrand.current.text)
}

@Composable
private fun BodyText(text: String, modifier: Modifier = Modifier) {
    Text(text, modifier, style = Type.Body, color = LocalBrand.current.text)
}

/** A message that TalkBack reads when it appears. An error carries a triangle mark, not a colour. */
@Composable
private fun Message(text: String, isError: Boolean = false) {
    val brand = LocalBrand.current
    Row(
        Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
        horizontalArrangement = Arrangement.spacedBy(Space.s12),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // The mark grows with the text, so it stays a clear sign at large font sizes.
        if (isError) StateShapeIcon(StateShape.ERROR, brand.text, Modifier.size(with(LocalDensity.current) { 28.sp.toDp() }))
        Text(text, style = Type.BodyStrong, color = brand.text)
    }
}

@Composable
private fun StepHeading(number: Int, text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(Space.s12), verticalAlignment = Alignment.CenterVertically) {
        StepBadge(number)
        CardHeading("$number. $text".substringAfter(". "), Modifier.semantics { contentDescription = "Step $number. $text" })
    }
}

/** A pairing field: a labelled box with a 3 dp border that turns to the focus colour. */
@Composable
private fun EntryField(
    label: String,
    hint: String,
    value: String,
    onValue: (String) -> Unit,
    keyboard: KeyboardType,
    action: ImeAction,
) {
    val brand = LocalBrand.current
    var focused by remember { mutableStateOf(false) }
    val focus = LocalFocusManager.current
    // The keyboard covers the lower half of the page. Keep the field and its label above it.
    val bring = remember { BringIntoViewRequester() }
    val keyboardHeight = WindowInsets.ime.getBottom(LocalDensity.current)
    LaunchedEffect(focused, keyboardHeight) { if (focused && keyboardHeight > 0) bring.bringIntoView() }
    Column(Modifier.bringIntoViewRequester(bring), verticalArrangement = Arrangement.spacedBy(Space.s8)) {
        Text(label.uppercase(), Modifier.clearAndSetSemantics {}, style = Type.Label, color = brand.text)
        BasicTextField(
            value = value,
            onValueChange = onValue,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 56.dp)
                .background(brand.ground, RoundedCornerShape(Radius.button))
                .border(Border.solid, if (focused) brand.focus else brand.border, RoundedCornerShape(Radius.button))
                .onFocusChanged { focused = it.isFocused }
                .padding(horizontal = Space.s16, vertical = Space.s16)
                .semantics { contentDescription = "$label. $hint" },
            textStyle = Type.Body.copy(color = brand.text),
            singleLine = true,
            cursorBrush = SolidColor(brand.focus),
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false,
                keyboardType = keyboard, imeAction = action,
            ),
            keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
            decorationBox = { field ->
                Box(contentAlignment = Alignment.CenterStart) {
                    if (value.isEmpty()) {
                        Text(
                            hint, Modifier.clearAndSetSemantics {},
                            style = Type.Body, color = brand.text.copy(alpha = 0.6f),
                        )
                    }
                    field()
                }
            },
        )
    }
}

@Composable
fun PairingScreen(
    draft: PairingDraft,
    onAddress: (String) -> Unit,
    onCode: (String) -> Unit,
    onUseScan: (Proposal) -> Unit,
    onIgnoreScan: () -> Unit,
    error: String?,
    replays: List<String>,
    onScan: () -> Unit,
    onStart: () -> Unit,
    onReplay: (String) -> Unit,
) {
    val brand = LocalBrand.current
    // The entrance plays once, the first time the app opens, and never with "Remove animations" on.
    var entered by rememberSaveable { mutableStateOf(false) }
    val animate = !entered && !rememberReduceMotion()
    androidx.compose.runtime.LaunchedEffect(Unit) { entered = true }
    val focus = LocalFocusManager.current
    // An address error shows under the field, which can be off screen when Start drive is pressed.
    // Scroll the field and its error back into view, clear of the status bar.
    val errorBring = remember { BringIntoViewRequester() }
    var fieldSize by remember { mutableStateOf(IntSize.Zero) }
    val density = LocalDensity.current
    val clearTop = WindowInsets.statusBars.getTop(density) + with(density) { Space.s24.toPx() }
    LaunchedEffect(error) {
        if (error != null) {
            withFrameNanos {} // the error row has no place on screen until the next frame
            errorBring.bringIntoView(Rect(0f, -clearTop, fieldSize.width.toFloat(), fieldSize.height.toFloat()))
        }
    }
    // A scanned address waits for a yes or a no. Bring the question into view when it appears.
    val scanBring = remember { BringIntoViewRequester() }
    var scanSize by remember { mutableStateOf(IntSize.Zero) }
    val proposed = draft.asked
    LaunchedEffect(proposed) {
        if (proposed != null) {
            withFrameNanos {}
            scanBring.bringIntoView(Rect(0f, -clearTop, scanSize.width.toFloat(), scanSize.height.toFloat()))
        }
    }

    Box(Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState())) {
        // The hero sheet, with the bowl-curved bottom edge of the site's sections.
        Column(
            Modifier
                .fillMaxWidth()
                .background(brand.sheet, BowlShape(Radius.bowl))
                .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal))
                .padding(start = Space.page, end = Space.page, top = Space.s16, bottom = Space.s48 + Radius.bowl / 2),
            verticalArrangement = Arrangement.spacedBy(Space.s16),
        ) {
            BrandLockup(onSignal = !brand.dark, Modifier.entrance(0, animate))
            Spacer(Modifier.height(Space.s8))
            Text(
                "PAIR WITH THE CAR", Modifier.entrance(1, animate).semantics { heading() },
                style = Type.DisplayL, color = brand.text,
            )
            Text(
                "Scan the QR on the dash, or type the car address.", Modifier.entrance(2, animate),
                style = Type.Lede, color = brand.text,
            )
        }

        Column(
            Modifier
                .fillMaxWidth()
                .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))
                .padding(start = Space.page, end = Space.page, top = Space.s8, bottom = Space.s32),
            verticalArrangement = Arrangement.spacedBy(Space.cardGap),
        ) {
            PoCard(Modifier.entrance(3, animate)) {
                StepHeading(1, "Join the car network")
                BodyText("Connect this phone to the car computer's local network.")
            }
            PoCard(Modifier.entrance(4, animate)) {
                StepHeading(2, "Find the car")
                PoButton("Scan dash QR", onScan, Modifier.fillMaxWidth())
                if (proposed != null) {
                    Notice(
                        heading = draft.proposalHeading,
                        body = draft.proposal,
                        modifier = Modifier
                            .bringIntoViewRequester(scanBring)
                            .onSizeChanged { scanSize = it }
                            .semantics { liveRegion = LiveRegionMode.Polite },
                    ) {
                        // One button per question. A press that is still held when the question
                        // changes ends with the old button, so its release accepts nothing: the
                        // new button was never pressed.
                        key(proposed) {
                            PoButton("Use this address", { onUseScan(proposed) }, Modifier.fillMaxWidth(), primary = true)
                        }
                        PoButton(draft.ignoreLabel, onIgnoreScan, Modifier.fillMaxWidth())
                    }
                }
                Column(
                    Modifier.bringIntoViewRequester(errorBring).onSizeChanged { fieldSize = it },
                    verticalArrangement = Arrangement.spacedBy(Space.s12),
                ) {
                    EntryField(
                        "Car address", CarAddress.EXAMPLE, draft.address, onAddress,
                        KeyboardType.Uri, ImeAction.Next,
                    )
                    // Reading needs no code. The code only unlocks settings requests.
                    EntryField(
                        "Code on the car screen", "Only to change settings", draft.code.orEmpty(), onCode,
                        KeyboardType.Ascii, ImeAction.Done,
                    )
                    error?.let { Message(it, isError = true) }
                }
            }
            Notice(
                Presenter.OPEN_TO_READ.substringBefore(". "),
                Presenter.OPEN_TO_READ.substringAfter(". "),
                Modifier.entrance(5, animate),
            )
            PoCard(Modifier.entrance(6, animate)) {
                StepHeading(3, "Start the drive")
                BodyText("The dash shows every warning, with or without this phone.")
                PoButton(
                    "Start drive", {
                        focus.clearFocus()
                        onStart()
                    },
                    Modifier.fillMaxWidth(), primary = true,
                )
            }

            if (replays.isNotEmpty()) {
                Spacer(Modifier.height(Space.s8))
                PoCard {
                    CardHeading("Demo drive")
                    BodyText("Try the live screen and the vibration from a recording file. A demo stays in the app.")
                    for (asset in replays) {
                        val placeholder = asset.startsWith("PLACEHOLDER")
                        val recorded = Presenter.recordedLabel(asset)
                        if (placeholder) {
                            PlaceholderChip()
                            BodyText("A hand-made example. It holds no measured output.")
                        }
                        if (recorded != null) {
                            // A recorded run says where it came from before it plays.
                            LabelChip(recorded, brand.text, brand.ground)
                            BodyText(Presenter.RECORDED_DETAIL)
                        }
                        PoButton(
                            if (placeholder) "Play placeholder replay" else "Play ${asset.removeSuffix(".jsonl")}",
                            { onReplay(asset) }, Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
            Text(Presenter.PROTOTYPE_LONG, style = Type.Small, color = brand.text)
        }
    }
    // The status bar keeps the sheet colour, so scrolled cards never run under the clock.
    Box(
        Modifier
            .fillMaxWidth()
            .windowInsetsTopHeight(WindowInsets.statusBars)
            .background(brand.sheet),
    )
    }
}

@Composable
fun ScanScreen(error: String?, onCode: (PairingQr) -> Unit, onError: (String) -> Unit, onTypeInstead: () -> Unit) {
    val brand = LocalBrand.current
    Page {
        PageHeading("Scan the dash QR", "Point the camera at the QR on the dash.")
        Box(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(Radius.card))
                .border(Border.solid, brand.border, RoundedCornerShape(Radius.card)),
        ) {
            QrScanner(onCode, onError)
        }
        error?.let { Message(it, isError = true) }
        PoButton("Enter address", onTypeInstead, Modifier.fillMaxWidth())
    }
}

@Composable
fun DriveLogScreen(drive: DriveSession) {
    val brand = LocalBrand.current
    val flow = remember(drive) { drive.episodes }
    val episodes by flow.collectAsStateWithLifecycle(initialValue = emptyList())
    val logError by drive.logError.collectAsStateWithLifecycle()
    val format = remember { DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT) }
    val insets = WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal).asPaddingValues()
    LazyColumn(
        Modifier.fillMaxSize().padding(insets),
        contentPadding = pagePadding,
        verticalArrangement = Arrangement.spacedBy(Space.cardGap),
    ) {
        item { PageHeading("Drive log", "Siren episodes this phone saw.") }
        if (logError) item { Message("A drive log entry could not be saved.", isError = true) }
        if (episodes.isEmpty()) {
            item { Notice("No siren episodes yet", "Each one is listed here with its start, how long it was seen, and its pattern.") }
        }
        items(episodes, key = { it.id }) { episode ->
            PoCard {
                val pattern = Presenter.pattern(runCatching { Pattern.valueOf(episode.pattern) }.getOrDefault(Pattern.none))
                FlowRow(
                    Modifier.fillMaxWidth().semantics(mergeDescendants = true) {},
                    horizontalArrangement = Arrangement.spacedBy(Space.s12),
                    verticalArrangement = Arrangement.spacedBy(Space.s8),
                    itemVerticalAlignment = Alignment.CenterVertically,
                ) {
                    CardHeading(pattern.ifEmpty { "Pattern unknown" })
                    // The source is a word on a chip. LIVE is outlined, a replay or a mix is solid,
                    // and an entry from placeholder data carries the PLACEHOLDER chip.
                    for (label in Presenter.logLabels(episode.source)) {
                        when {
                            label == Source.LIVE.name -> Text(
                                "LIVE",
                                Modifier
                                    .border(2.dp, brand.border, RoundedCornerShape(Radius.chip))
                                    .padding(horizontal = Space.s12, vertical = 6.dp),
                                style = Type.Label, color = brand.text,
                            )
                            label == Presenter.PLACEHOLDER_LABEL -> PlaceholderChip()
                            else -> LabelChip(label, brand.text, brand.ground)
                        }
                    }
                }
                BodyText(format.format(Date(episode.startedMs)))
                Text("${Presenter.age(episode.durationMs)} observed", style = Type.BodyStrong, color = brand.text)
            }
        }
    }
}

@Composable
fun SettingsScreen(drive: DriveSession, mode: Source?, view: DriveView?) {
    val brand = LocalBrand.current
    val reply by drive.settings.collectAsStateWithLifecycle()
    val placeholder by drive.placeholder.collectAsStateWithLifecycle()
    val recordedMixed by drive.recordedMixed.collectAsStateWithLifecycle()
    val recording by drive.recording.collectAsStateWithLifecycle()
    val carAddress by drive.carAddress.collectAsStateWithLifecycle()
    val paired by drive.paired.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val notificationManager = context.getSystemService(NotificationManager::class.java)
    Page {
        PageHeading("Settings")
        if (view != null && view.source != Source.LIVE) {
            // A replay or a mix is labelled on every screen that shows anything from it.
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(Space.s8),
                verticalArrangement = Arrangement.spacedBy(Space.s8),
                itemVerticalAlignment = Alignment.CenterVertically,
            ) {
                for (label in Presenter.labels(view.source, recordedMixed = recordedMixed, recording = recording)) {
                    LabelChip(label, brand.text, brand.ground)
                }
                if (placeholder) PlaceholderChip()
            }
        }

        PoCard {
            CardHeading("Pull-over side")
            BodyText("The arrow shows the side to pull over to. It does not show where the siren is.")
            view?.frame?.let {
                Text("Car reports ${it.side.name}.", style = Type.BodyStrong, color = brand.text)
            }
            if (mode != Source.LIVE) {
                BodyText("Start a drive to send a request to the car.")
            } else if (!paired) {
                // Reading needs no code. A settings request does, so the buttons stay off without one.
                Message(Presenter.SETTINGS_NEED_CODE)
            }
            val canAsk = mode == Source.LIVE && paired && reply?.outcome != SettingsOutcome.SENDING
            for (side in listOf(Side.left, Side.right)) {
                PoButton("Request ${side.name}", { drive.requestSide(side) }, Modifier.fillMaxWidth(), enabled = canAsk)
            }
            reply?.let { SettingsReplyNotice(it) }
        }

        // The address in use is on screen for the whole of a live drive.
        carAddress?.let {
            PoCard(Modifier.semantics(mergeDescendants = true) {}) {
                CardHeading("Car address")
                BodyText("This drive reads the car at:")
                Text(it, style = Type.BodyStrong, color = brand.text)
            }
        }

        PoCard {
            CardHeading("Alerts")
            BodyText("A siren alert can open over the lock screen and vibrate the phone.")
            if (Build.VERSION.SDK_INT >= 34) {
                PoButton(
                    "Full-screen alert access", {
                        context.startActivity(
                            Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT)
                                .setData(Uri.fromParts("package", context.packageName, null)),
                        )
                    },
                    Modifier.fillMaxWidth(),
                )
            }
            PoButton(
                "Notification settings", {
                    context.startActivity(
                        Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                            .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName),
                    )
                },
                Modifier.fillMaxWidth(),
            )
            if (!notificationManager.areNotificationsEnabled()) {
                Message("Notifications are off. The app still shows alerts on screen.")
            }
        }

        PoCard {
            CardHeading("About")
            BodyText(Presenter.PROTOTYPE_LONG)
            BodyText("The dash shows every warning, with or without this phone.")
            BodyText("Fonts: Barlow Condensed and Inter Tight, under the SIL Open Font License 1.1.")
            Text("Version ${BuildInfo.version(context)}", style = Type.Small, color = brand.text)
        }
    }
}

/** The car's answer to a request: a word, a mark and the car's own reason. A refusal is normal. */
@Composable
private fun SettingsReplyNotice(status: SettingsStatus) {
    val brand = LocalBrand.current
    val (word, mark) = when (status.outcome) {
        SettingsOutcome.SENDING -> "Sending request" to ReplyMark.DOTS
        SettingsOutcome.ACCEPTED -> "Accepted" to ReplyMark.TICK
        SettingsOutcome.REFUSED -> "Refused" to ReplyMark.CROSS
        SettingsOutcome.ERROR -> "Settings error" to ReplyMark.CROSS
        SettingsOutcome.DENIED -> "Not changed" to ReplyMark.CROSS
        SettingsOutcome.NO_REPLY -> "No reply" to ReplyMark.CROSS
    }
    val body = when (status.outcome) {
        SettingsOutcome.SENDING -> null
        SettingsOutcome.ACCEPTED, SettingsOutcome.REFUSED ->
            if (status.detail.isEmpty()) "The car gave no reason." else "The car said: ${status.detail}."
        SettingsOutcome.ERROR -> status.detail.ifEmpty { "The answer made no sense." }
        SettingsOutcome.DENIED -> status.detail
        SettingsOutcome.NO_REPLY -> "No settings reply from the car."
    }
    Notice(
        heading = word, body = body,
        modifier = Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
        mark = { Canvas(Modifier.size(32.dp).clearAndSetSemantics {}) { replyMark(mark, brand.text) } },
    ) {
        if (status.outcome == SettingsOutcome.REFUSED) {
            Text("A request is never a command. The car decides.", style = Type.Small, color = brand.text)
        }
    }
}

private enum class ReplyMark { DOTS, TICK, CROSS }

private fun DrawScope.replyMark(mark: ReplyMark, color: Color) {
    val unit = size.minDimension / 24f
    scale(unit, unit, pivot = Offset.Zero) {
        val line = Stroke(3f, cap = StrokeCap.Round)
        when (mark) {
            ReplyMark.DOTS -> for (x in listOf(5f, 12f, 19f)) drawCircle(color, 2.6f, Offset(x, 12f))
            ReplyMark.TICK -> {
                drawCircle(color, 10.5f, Offset(12f, 12f), style = Stroke(3f))
                drawLine(color, Offset(7.5f, 12.5f), Offset(10.8f, 15.8f), line.width, StrokeCap.Round)
                drawLine(color, Offset(10.8f, 15.8f), Offset(16.5f, 8.8f), line.width, StrokeCap.Round)
            }
            ReplyMark.CROSS -> {
                drawCircle(color, 10.5f, Offset(12f, 12f), style = Stroke(3f))
                drawLine(color, Offset(8.2f, 8.2f), Offset(15.8f, 15.8f), line.width, StrokeCap.Round)
                drawLine(color, Offset(15.8f, 8.2f), Offset(8.2f, 15.8f), line.width, StrokeCap.Round)
            }
        }
    }
}

internal object BuildInfo {
    fun version(context: android.content.Context): String =
        runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull() ?: "0.1"
}

/** Colours for the bottom bar. On the drive it takes the state colours; elsewhere the brand colours. */
data class NavColors(val ground: Color, val text: Color, val rule: Color, val pill: Color, val onPill: Color, val ruleWidth: Float) {
    companion object {
        fun of(brand: BrandTheme) = NavColors(brand.ground, brand.text, brand.border, Brand.Signal, Brand.Ink, 3f)
        fun of(palette: StatePalette) = NavColors(
            Color.Transparent, palette.text, palette.text.copy(alpha = 0.35f), palette.chipGround, palette.chipText, 1f,
        )
    }
}

/**
 * The bottom bar: Drive, Log, Settings. The chosen tab has a filled pill round its mark, so the
 * choice is a shape as well as a colour. Each target is at least 64 dp tall.
 */
@Composable
fun NavBar(selected: Tab, onSelect: (Tab) -> Unit, colors: NavColors, modifier: Modifier = Modifier) {
    val density = LocalDensity.current
    // Labels follow the font scale up to 1.6, then the three tabs would no longer fit side by side.
    val labelStyle = Type.Label.copy(
        fontSize = Type.Label.fontSize * (density.fontScale.coerceAtMost(1.6f) / density.fontScale),
        color = colors.text, textAlign = TextAlign.Center,
    )
    Column(modifier.fillMaxWidth().background(colors.ground)) {
        Box(Modifier.fillMaxWidth().height(colors.ruleWidth.dp).background(colors.rule))
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.s8, vertical = Space.s4)) {
            for (tab in Tab.entries) {
                val chosen = tab == selected
                Column(
                    Modifier
                        .weight(1f)
                        .defaultMinSize(minHeight = Space.tapDriving)
                        .clip(RoundedCornerShape(Radius.button))
                        .selectable(chosen, role = Role.Tab, onClick = { onSelect(tab) })
                        .padding(vertical = Space.s8),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(Space.s4, Alignment.CenterVertically),
                ) {
                    Box(
                        Modifier
                            .size(width = 64.dp, height = 32.dp)
                            .background(if (chosen) colors.pill else Color.Transparent, RoundedCornerShape(50)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Canvas(Modifier.size(24.dp).clearAndSetSemantics {}) {
                            tabMark(tab, if (chosen) colors.onPill else colors.text)
                        }
                    }
                    Text(tab.name.uppercase(), style = labelStyle)
                }
            }
        }
    }
}

/** Our own marks on a 24 grid: the turn arrow of the brand mark, a list, and two sliders. */
private fun DrawScope.tabMark(tab: Tab, color: Color) {
    val unit = size.minDimension / 24f
    scale(unit, unit, pivot = Offset.Zero) {
        when (tab) {
            Tab.Drive -> {
                val turn = androidx.compose.ui.graphics.Path().apply {
                    moveTo(6f, 21f)
                    lineTo(6f, 15f)
                    cubicTo(6f, 11f, 9f, 9f, 12.5f, 9f)
                    lineTo(15f, 9f)
                }
                drawPath(turn, color, style = Stroke(3.4f, cap = StrokeCap.Round))
                val head = androidx.compose.ui.graphics.Path().apply {
                    moveTo(14f, 3.5f)
                    lineTo(20.5f, 9f)
                    lineTo(14f, 14.5f)
                    close()
                }
                drawPath(head, color)
            }
            Tab.Log -> for (y in listOf(6f, 12f, 18f)) {
                drawCircle(color, 1.7f, Offset(4.5f, y))
                drawLine(color, Offset(9f, y), Offset(20f, y), 3f, StrokeCap.Round)
            }
            Tab.Settings -> {
                drawLine(color, Offset(4f, 8f), Offset(20f, 8f), 3f, StrokeCap.Round)
                drawLine(color, Offset(4f, 16f), Offset(20f, 16f), 3f, StrokeCap.Round)
                drawCircle(color, 3.4f, Offset(9f, 8f))
                drawCircle(color, 3.4f, Offset(15f, 16f))
            }
        }
    }
}

@Suppress("unused")
private fun Density.unusedSize() = Size.Zero
