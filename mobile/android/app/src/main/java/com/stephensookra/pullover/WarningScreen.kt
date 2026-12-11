package com.stephensookra.pullover

import android.os.Build
import android.view.RoundedCorner
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.layout.Placeable
import androidx.compose.ui.layout.SubcomposeLayout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

// The warning screen (DESIGN.md sections 8 and 9): the same layout as the dash, full screen, in
// state colours only. Safety rules beat style here:
//   - word plus shape plus tone for every state, never colour alone;
//   - the state word and the action are the biggest things, sized from the screen;
//   - state changes are cuts: nothing fades, slides or scales;
//   - one thing moves, the white alert frame, and it steps once per second (the limit is 3);
//   - with "Remove animations" on, the frame stays solid.

/** Text on the warning screen follows the font scale up to this, where the screen has room. */
private const val MAX_TEXT_SCALE = 2f

@Composable
fun WarningScreen(
    view: ScreenView,
    night: Boolean,
    modifier: Modifier = Modifier,
    controls: @Composable ColumnScope.(StatePalette) -> Unit = {},
) {
    val palette = StatePalette.of(view.tone, night)
    val system = LocalDensity.current
    // Spoken when the screen means something new or a notice changes, not on every age tick.
    val spoken = remember(view.key, view.notices, view.labels) { view.announcement }

    BoxWithConstraints(modifier.fillMaxSize().background(palette.ground)) {
        val w = maxWidth / 100
        val h = maxHeight / 100
        val u = min(maxWidth, maxHeight) / 100
        val tall = maxHeight >= maxWidth
        val frame = when {
            view.alert -> u * 2.2f
            palette.frame -> u * 1.6f
            else -> 0.dp
        }
        val sizes = Sizes(w, h, u, tall)
        // The shape is half of the state. In the tall layout it never gets less than this.
        val shapeFloor = if (tall) min(w * 30, h * 17) else 0.dp

        palette.stripe?.let { FaultStripes(it, band = u * 4, Modifier.matchParentSize()) }

        // The state word and the action are sized from the screen and never change with the font
        // scale. All other text follows the font scale as far as the screen has room for it: the
        // largest step that still leaves the shape its floor is the one drawn.
        SubcomposeLayout(
            Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(frame),
        ) { constraints ->
            val loose = constraints.copy(minHeight = 0, maxHeight = Constraints.Infinity)
            val steps = textSteps(system.fontScale)
            var chosen = steps.last()
            var bottom: Placeable? = null
            for (step in steps) {
                val scaled = Density(system.density, step)
                val below = subcompose("controls $step") {
                    CompositionLocalProvider(LocalDensity provides scaled) {
                        Column(Modifier.fillMaxWidth()) { controls(palette) }
                    }
                }.first().measure(loose)
                val words = subcompose("probe $step") {
                    CompositionLocalProvider(LocalDensity provides scaled) {
                        StateBody(view, palette, sizes, spoken, measureOnly = true)
                    }
                }.first().measure(loose)
                bottom = below
                chosen = step
                if (words.height + below.height + shapeFloor.roundToPx() <= constraints.maxHeight) break
            }
            val below = checkNotNull(bottom)
            val bodyHeight = (constraints.maxHeight - below.height).coerceAtLeast(0)
            val body = subcompose("body") {
                CompositionLocalProvider(LocalDensity provides Density(system.density, chosen)) {
                    StateBody(view, palette, sizes, spoken, measureOnly = false)
                }
            }.first().measure(Constraints.fixed(constraints.maxWidth, bodyHeight))
            layout(constraints.maxWidth, constraints.maxHeight) {
                body.place(0, 0)
                below.place(0, bodyHeight)
            }
        }

        if (frame > 0.dp) {
            EdgeFrame(
                color = palette.accent, width = frame, stepping = view.alert,
                modifier = Modifier.matchParentSize(),
            )
        }
    }
}

/** Font scale steps to try, largest first, ending at the design size. */
internal fun textSteps(fontScale: Float): List<Float> {
    val top = fontScale.coerceIn(1f, MAX_TEXT_SCALE)
    return (listOf(top) + listOf(1.8f, 1.6f, 1.45f, 1.3f, 1.15f, 1f).filter { it < top }).distinct()
}

/** The units of DESIGN.md section 8: w and h are 1% of the screen, u is 1% of its shorter side. */
private class Sizes(val w: Dp, val h: Dp, val u: Dp, val tall: Boolean)

/**
 * Labels, shape, words, notices and facts. With `measureOnly` the body takes its natural height
 * and leaves the shape out, so the caller can see how much room the words need.
 */
@Composable
private fun StateBody(view: ScreenView, palette: StatePalette, sizes: Sizes, spoken: String, measureOnly: Boolean) {
    val w = sizes.w
    val h = sizes.h
    val u = sizes.u
    val tall = sizes.tall
    val density = LocalDensity.current
    /** A size taken from the screen, as sp that ignores the font scale. */
    fun fixed(size: Dp): TextUnit = with(density) { size.toSp() }
    /** A size taken from the screen that also follows the font scale step in use. */
    fun scaled(size: Dp, floor: Dp): TextUnit = maxOf(size, floor).value.sp

    Column(if (measureOnly) Modifier.fillMaxWidth() else Modifier.fillMaxSize()) {
        if (view.labels.isNotEmpty()) {
            FlowRow(
                Modifier.fillMaxWidth().padding(start = u * 4, end = u * 4, top = u * 3),
                horizontalArrangement = Arrangement.spacedBy(u * 1.2f),
                verticalArrangement = Arrangement.spacedBy(u * 1.2f),
            ) {
                val style = stateBody(scaled(u * 3.6f, 10.dp), FontWeight.ExtraBold).copy(letterSpacing = 0.04.em)
                for (label in view.labels) LabelChip(label, palette.chipGround, palette.chipText, style = style)
            }
        }

        val words: @Composable (Modifier, Boolean) -> Unit = { wordsModifier, centred ->
            Column(
                wordsModifier,
                horizontalAlignment = if (centred) Alignment.CenterHorizontally else Alignment.Start,
            ) {
                val align = if (centred) TextAlign.Center else TextAlign.Start
                val wordSize = when {
                    tall -> if (view.alert) w * 13 else w * 17
                    view.alert -> min(h * 13, w * 6)
                    else -> min(h * 21, w * 9.2f)
                }
                StateWord(
                    view.word, fixed(maxOf(wordSize, 22.dp)), palette.text, align,
                    Modifier.semantics {
                        heading()
                        liveRegion = if (view.alert) LiveRegionMode.Assertive else LiveRegionMode.Polite
                        contentDescription = spoken
                    },
                )
                view.action?.let {
                    val actionSize = if (tall) w * 19 else min(h * 22, w * 10)
                    Spacer(Modifier.height(u * 1.2f))
                    // The largest text on the screen. TalkBack hears it with the state word.
                    StateWord(it, fixed(maxOf(actionSize, 28.dp)), palette.text, align, Modifier.clearAndSetSemantics {})
                }
                Spacer(Modifier.height(u * 3))
                BasicText(
                    view.line,
                    style = stateBody(scaled(u * if (tall) 5.4f else 5.8f, 12.dp), FontWeight.SemiBold)
                        .copy(color = palette.text, textAlign = align),
                )
                view.recall?.let {
                    Spacer(Modifier.height(u * 2))
                    BasicText(
                        it,
                        style = stateBody(scaled(u * if (tall) 4.8f else 5f, 12.dp), FontWeight.SemiBold)
                            .copy(color = palette.muted, textAlign = align),
                    )
                }
                view.reminder?.let {
                    Spacer(Modifier.height(u * 3))
                    BasicText(
                        it,
                        Modifier
                            .border(u * 0.6f, palette.text, RoundedCornerShape(Radius.chip))
                            .padding(horizontal = u * 3, vertical = u * 1.6f)
                            .clearAndSetSemantics {},
                        style = stateBody(scaled(u * 5.4f, 12.dp), FontWeight.ExtraBold)
                            .copy(color = palette.text, textAlign = align),
                    )
                }
            }
        }

        val middle = (if (measureOnly) Modifier else Modifier.weight(1f))
            .fillMaxWidth().padding(horizontal = w * 6, vertical = h * 2)
        if (tall) {
            Column(middle, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                if (!measureOnly) {
                    StateShapeIcon(
                        view.shape, palette.accent,
                        Modifier.weight(1f, fill = false).widthIn(max = w * 56).heightIn(max = h * 34),
                    )
                }
                Spacer(Modifier.height(h * 2.5f))
                words(Modifier.fillMaxWidth(), true)
            }
        } else {
            // Wide: words on one side, the shape on the other. The arrow sits on the pull-over side.
            val shapeFirst = view.shape != StateShape.ARROW_RIGHT
            val shapeWidth = if (view.alert) w * 34 else w * 32
            Row(middle, horizontalArrangement = Arrangement.spacedBy(w * 5), verticalAlignment = Alignment.CenterVertically) {
                val shape: @Composable () -> Unit = {
                    // While measuring, a blank box holds the shape's width so the words wrap the same way.
                    if (measureOnly) {
                        Spacer(Modifier.width(shapeWidth))
                    } else {
                        StateShapeIcon(view.shape, palette.accent, Modifier.widthIn(max = shapeWidth).heightIn(max = h * 62))
                    }
                }
                if (shapeFirst) shape()
                words(Modifier.weight(1f), false)
                if (!shapeFirst) shape()
            }
        }

        if (view.notices.isNotEmpty()) {
            Column(
                Modifier.fillMaxWidth().padding(start = u * 4, end = u * 4, bottom = u * 2),
                verticalArrangement = Arrangement.spacedBy(u),
            ) {
                val size = scaled(u * if (tall) 4.2f else 3.8f, 11.dp)
                for (notice in view.notices) NoticeLine(notice, size, palette.text)
            }
        }

        if (view.facts.isNotEmpty()) {
            Box(Modifier.fillMaxWidth().height(maxOf(u * 0.3f, 1.dp)).background(palette.text.copy(alpha = 0.35f)))
            FlowRow(
                Modifier.fillMaxWidth().padding(horizontal = u * 4, vertical = u * 2),
                horizontalArrangement = Arrangement.spacedBy(u * 5),
                verticalArrangement = Arrangement.spacedBy(u),
            ) {
                val size = scaled(u * if (tall) 3.6f else 3.4f, 10.dp)
                for (fact in view.facts) {
                    Row(
                        Modifier.semantics(mergeDescendants = true) {},
                        horizontalArrangement = Arrangement.spacedBy(u * 1.4f),
                    ) {
                        BasicText(fact.name, style = stateBody(size, FontWeight.SemiBold).copy(color = palette.muted))
                        BasicText(fact.value, style = stateBody(size, FontWeight.ExtraBold).copy(color = palette.text))
                    }
                }
            }
        }
    }
}

private fun stateBody(size: TextUnit, weight: FontWeight) =
    Type.Body.copy(fontSize = size, fontWeight = weight, lineHeight = 1.15.em)

/**
 * The state word or the action, in display type sized from the screen. It shrinks in steps
 * before it would ever clip, and a word is never broken in the middle.
 */
@Composable
private fun StateWord(text: String, size: TextUnit, color: Color, align: TextAlign, modifier: Modifier = Modifier) {
    BasicText(
        text,
        modifier,
        style = TextStyle(
            fontFamily = DisplayFamily, fontWeight = FontWeight.ExtraBold, lineHeight = 0.9.em,
            letterSpacing = 0.01.em, color = color, textAlign = align,
            platformStyle = androidx.compose.ui.text.PlatformTextStyle(includeFontPadding = false),
        ),
        maxLines = text.count { it == ' ' } + 1,
        autoSize = TextAutoSize.StepBased(minFontSize = size * 0.4f, maxFontSize = size, stepSize = size * 0.04f),
    )
}

/** A notice is a circled "i" plus a sentence. It rides on top of the state and never replaces it. */
@Composable
private fun NoticeLine(text: String, size: TextUnit, color: Color) {
    val dot = with(LocalDensity.current) { size.toDp() } * 1.25f
    Row(
        Modifier.clearAndSetSemantics {},
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(dot * 0.5f),
    ) {
        Box(Modifier.size(dot).border(dot * 0.11f, color, CircleShape), contentAlignment = Alignment.Center) {
            BasicText("i", style = stateBody(size * 0.8f, FontWeight.ExtraBold).copy(color = color, lineHeight = 1.em))
        }
        BasicText(text, style = stateBody(size, FontWeight.Bold).copy(color = color))
    }
}

/** The fault ground: 45 degree bands, `band` on and `band` off. */
@Composable
private fun FaultStripes(color: Color, band: Dp, modifier: Modifier = Modifier) {
    Canvas(modifier.clearAndSetSemantics {}) {
        val step = band.toPx()
        if (step <= 0f) return@Canvas
        clipRect {
            val path = Path()
            var x = -size.height - 2 * step
            while (x < size.width) {
                path.moveTo(x, size.height)
                path.lineTo(x + size.height, 0f)
                path.lineTo(x + size.height + step, 0f)
                path.lineTo(x + step, size.height)
                path.close()
                x += 2 * step
            }
            drawPath(path, color)
        }
    }
}

/**
 * The frame round the screen edge. Caution and fault: solid, in the accent colour. Alert: white,
 * stepping between 100% and 30% once per second as a hard step (500 ms each), which is one flash
 * per second against a limit of three. With "Remove animations" on it stays solid. The step is
 * driven by a clock, not an animation, so no system animation scale can speed it up.
 */
@Composable
private fun EdgeFrame(color: Color, width: Dp, stepping: Boolean, modifier: Modifier = Modifier) {
    val reduce = rememberReduceMotion()
    var bright by remember { mutableStateOf(true) }
    LaunchedEffect(stepping, reduce) {
        bright = true
        if (stepping && !reduce) {
            while (true) {
                delay(Presenter.ALERT_STEP_MS / 2)
                bright = !bright
            }
        }
    }
    val view = LocalView.current
    Canvas(modifier.clearAndSetSemantics {}) {
        // Follow the display's rounded corners where the system reports them.
        val outer = if (Build.VERSION.SDK_INT >= 31) {
            view.rootWindowInsets?.getRoundedCorner(RoundedCorner.POSITION_TOP_LEFT)?.radius?.toFloat() ?: 0f
        } else {
            0f
        }
        val line = width.toPx()
        val inner = (outer - line).coerceAtLeast(0f)
        val path = Path().apply {
            fillType = PathFillType.EvenOdd
            addRoundRect(RoundRect(0f, 0f, size.width, size.height, CornerRadius(outer, outer)))
            addRoundRect(
                RoundRect(line, line, size.width - line, size.height - line, CornerRadius(inner, inner)),
            )
        }
        drawPath(path, color, alpha = if (bright) 1f else 0.3f)
    }
}

/**
 * A control on the warning screen, in state colours only: an outline in the text colour, display
 * type, 64 dp tall. It does not animate; a press is shown by a flat fill.
 */
@Composable
fun StateButton(text: String, palette: StatePalette, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    val focused by source.collectIsFocusedAsState()
    Box(
        modifier
            .defaultMinSize(minHeight = Space.tapDriving)
            .background(
                if (pressed || focused) palette.text.copy(alpha = 0.22f) else Color.Transparent,
                RoundedCornerShape(Radius.button),
            )
            .border(Border.solid, palette.text, RoundedCornerShape(Radius.button))
            .clickable(source, indication = null, role = Role.Button, onClick = onClick)
            .padding(horizontal = Space.s16, vertical = Space.s12),
        contentAlignment = Alignment.Center,
    ) {
        BasicText(text.uppercase(), style = Type.Button.copy(color = palette.text, textAlign = TextAlign.Center))
    }
}

/** The line every in-car screen carries at all times. */
@Composable
fun PrototypeLine(palette: StatePalette, modifier: Modifier = Modifier) {
    BasicText(
        Presenter.PROTOTYPE_LINE,
        modifier.fillMaxWidth(),
        style = Type.Small.copy(color = palette.muted, textAlign = TextAlign.Center),
    )
}
