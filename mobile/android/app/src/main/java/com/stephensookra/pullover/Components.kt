package com.stephensookra.pullover

import androidx.activity.compose.LocalActivity
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

// Brand components for screens that are not the warning screen (DESIGN.md section 6): buttons,
// cards, chips, notices and the brand mark. None of these appear inside the warning screen.

/** Dark or light icons in the status and navigation bars, to suit the ground behind them. */
@Composable
fun SystemBarIcons(dark: Boolean) {
    val window = LocalActivity.current?.window ?: return
    val view = LocalView.current
    SideEffect {
        WindowCompat.getInsetsController(window, view).apply {
            isAppearanceLightStatusBars = dark
            isAppearanceLightNavigationBars = dark
        }
    }
}

/** Keeps the display on while a drive is on screen, like a phone in a mount. */
@Composable
fun KeepScreenOn() {
    val view = LocalView.current
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
}

/**
 * Content arriving once: 800 ms ease out from 48 dp lower and transparent, 80 ms between siblings.
 * With "Remove animations" on it does not run.
 */
@Composable
fun Modifier.entrance(index: Int, enabled: Boolean): Modifier {
    val progress = remember { Animatable(if (enabled) 0f else 1f) }
    val distance = with(LocalDensity.current) { Motion.entranceOffset.toPx() }
    LaunchedEffect(Unit) {
        if (progress.value < 1f) {
            delay(index.toLong() * Motion.ENTRANCE_STAGGER_MS)
            progress.animateTo(1f, tween(Motion.ENTRANCE_MS, easing = Motion.EaseOut))
        }
    }
    return graphicsLayer {
        alpha = progress.value
        translationY = (1f - progress.value) * distance
    }
}

/** The brand mark: a Signal rounded square with an Ink "turn right" arrow (web/site/public/art/mark.svg). */
@Composable
fun BrandMark(size: Dp, modifier: Modifier = Modifier) {
    val turn = remember { PathParser().parsePathString("M19 53V38c0-10 7-15 16-15h8").toPath() }
    val head = remember { PathParser().parsePathString("M39 9l16 14-16 14z").toPath() }
    Canvas(modifier.size(size).clearAndSetSemantics {}) {
        val unit = this.size.minDimension / 64f
        scale(unit, unit, pivot = Offset.Zero) {
            drawRoundRect(Brand.Signal, size = Size(64f, 64f), cornerRadius = CornerRadius(15f, 15f))
            drawPath(turn, Brand.Ink, style = Stroke(9f, cap = StrokeCap.Round))
            drawPath(head, Brand.Ink)
        }
    }
}

/**
 * The mark beside the name in display type. On a Signal ground the lockup sits in an Ink pill,
 * so the Signal mark keeps its shape.
 */
@Composable
fun BrandLockup(onSignal: Boolean, modifier: Modifier = Modifier) {
    val pill = if (onSignal) {
        Modifier
            .background(Brand.Ink, RoundedCornerShape(Radius.button))
            .padding(start = Space.s8, end = Space.s16, top = Space.s8, bottom = Space.s8)
    } else {
        Modifier
    }
    Row(
        modifier.then(pill).semantics(mergeDescendants = true) {},
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.s12),
    ) {
        BrandMark(40.dp)
        Text("PULL OVER", style = Type.DisplayS, color = Brand.Paper)
    }
}

/** A sheet whose bottom edge is a shallow bowl, like the section edges on the site. */
class BowlShape(private val depth: Dp) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val d = with(density) { depth.toPx() }.coerceAtMost(size.height / 2)
        return Outline.Generic(
            Path().apply {
                moveTo(0f, 0f)
                lineTo(size.width, 0f)
                lineTo(size.width, size.height - d)
                quadraticTo(size.width / 2, size.height + d, 0f, size.height - d)
                close()
            },
        )
    }
}

private fun DrawScope.dashedOutline(color: Color, radius: Dp, inset: Dp = 0.dp) {
    val width = Border.dashed.toPx()
    val gap = inset.toPx() + width / 2
    val corner = (radius.toPx() - gap).coerceAtLeast(0f)
    drawRoundRect(
        color, Offset(gap, gap), Size(size.width - 2 * gap, size.height - 2 * gap), CornerRadius(corner, corner),
        style = Stroke(width, pathEffect = PathEffect.dashPathEffect(floatArrayOf(Border.dashOn.toPx(), Border.dashOff.toPx()))),
    )
}

/** A solid border with a hard, blur-free shadow under it. `press` is 0 at rest and 1 when pressed. */
private fun DrawScope.sticker(ground: Color, border: Color, shadow: Color?, radius: Dp, press: Float = 0f) {
    val corner = CornerRadius(radius.toPx(), radius.toPx())
    val body = Size(size.width - HardShadow.restX.toPx(), size.height - HardShadow.restY.toPx())
    val move = Offset(HardShadow.pressedMoveX.toPx() * press, HardShadow.pressedMoveY.toPx() * press)
    if (shadow != null) {
        val rest = Offset(HardShadow.restX.toPx(), HardShadow.restY.toPx())
        val pressed = Offset(HardShadow.pressedX.toPx(), HardShadow.pressedY.toPx())
        drawRoundRect(shadow, move + rest + (pressed - rest) * press, body, corner)
    }
    drawRoundRect(ground, move, body, corner)
    val half = Border.solid.toPx() / 2
    val inner = CornerRadius(corner.x - half, corner.y - half)
    drawRoundRect(
        border, move + Offset(half, half), Size(body.width - 2 * half, body.height - 2 * half), inner,
        style = Stroke(Border.solid.toPx()),
    )
}

/**
 * The brand button: display type, a 3 dp border and a hard shadow that shortens when pressed.
 * One primary button per screen. A disabled button has a dashed outline and no shadow.
 */
@Composable
fun PoButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    primary: Boolean = false,
    enabled: Boolean = true,
) {
    val brand = LocalBrand.current
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    val focused by source.collectIsFocusedAsState()
    val press by animateFloatAsState(if (pressed && enabled) 1f else 0f, tween(Motion.PRESS_MS), label = "press")
    val ground = if (primary) brand.primary else brand.card
    val ink = if (primary) brand.onPrimary else brand.text
    Box(
        modifier
            .defaultMinSize(minHeight = Space.tap + HardShadow.restY + 8.dp)
            .drawBehind {
                if (enabled) {
                    sticker(ground, brand.border, brand.shadow, Radius.button, press)
                } else {
                    val body = Size(size.width - HardShadow.restX.toPx(), size.height - HardShadow.restY.toPx())
                    val corner = CornerRadius(Radius.button.toPx(), Radius.button.toPx())
                    drawRoundRect(brand.ground, size = body, cornerRadius = corner)
                    val width = Border.dashed.toPx()
                    drawRoundRect(
                        brand.border, Offset(width / 2, width / 2), Size(body.width - width, body.height - width), corner,
                        style = Stroke(width, pathEffect = PathEffect.dashPathEffect(floatArrayOf(Border.dashOn.toPx(), Border.dashOff.toPx()))),
                    )
                }
                if (focused) {
                    // Focus ring: 3.2 dp solid, 3.2 dp off the edge.
                    val ring = 3.2.dp.toPx()
                    val body = Size(size.width - HardShadow.restX.toPx(), size.height - HardShadow.restY.toPx())
                    val corner = Radius.button.toPx() + ring * 1.5f
                    drawRoundRect(
                        brand.focus, Offset(-ring * 1.5f, -ring * 1.5f),
                        Size(body.width + ring * 3, body.height + ring * 3), CornerRadius(corner, corner), style = Stroke(ring),
                    )
                }
            }
            .clickable(source, indication = null, enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(end = HardShadow.restX, bottom = HardShadow.restY),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text.uppercase(),
            Modifier
                .offset {
                    IntOffset(
                        (HardShadow.pressedMoveX.toPx() * press).roundToInt(),
                        (HardShadow.pressedMoveY.toPx() * press).roundToInt(),
                    )
                }
                .padding(horizontal = Space.cardPad, vertical = Space.s12),
            style = Type.Button, color = ink, textAlign = TextAlign.Center,
        )
    }
}

/** A card: 3 dp border, radius 16, hard shadow. */
@Composable
fun PoCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val brand = LocalBrand.current
    Column(
        modifier
            .fillMaxWidth()
            .drawBehind { sticker(brand.card, brand.border, brand.shadow, Radius.card) }
            .padding(end = HardShadow.restX, bottom = HardShadow.restY)
            .padding(Space.cardPad),
        verticalArrangement = Arrangement.spacedBy(Space.s12),
        content = content,
    )
}

/** A dashed outline with a display heading: empty states and warnings such as "No pairing password". */
@Composable
fun Notice(
    heading: String,
    body: String?,
    modifier: Modifier = Modifier,
    mark: (@Composable () -> Unit)? = null,
    extra: @Composable ColumnScope.() -> Unit = {},
) {
    val brand = LocalBrand.current
    Column(
        modifier
            .fillMaxWidth()
            .drawBehind { dashedOutline(brand.border, Radius.card) }
            .padding(Space.cardPad),
        verticalArrangement = Arrangement.spacedBy(Space.s8),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.s8)) {
            mark?.invoke()
            Text(heading.uppercase(), Modifier.semantics { heading() }, style = Type.CardHeading, color = brand.text)
        }
        if (body != null) Text(body, style = Type.Body, color = brand.text)
        extra()
    }
}

/** A small upper case label on a flat ground: REPLAY, MIXED and the like. Radius 8, Inter Tight 800. */
@Composable
fun LabelChip(text: String, ground: Color, ink: Color, modifier: Modifier = Modifier, style: TextStyle = Type.Label) {
    Text(
        text.uppercase(),
        modifier
            .background(ground, RoundedCornerShape(Radius.chip))
            .padding(horizontal = Space.s12, vertical = 6.dp),
        style = style, color = ink,
    )
}

/** The PLACEHOLDER chip: Amber with a dashed inner outline and Ink text. Outside the warning screen only. */
@Composable
fun PlaceholderChip(modifier: Modifier = Modifier) {
    Text(
        Presenter.PLACEHOLDER_LABEL.uppercase(),
        modifier
            .background(Brand.Amber, RoundedCornerShape(Radius.chip))
            .drawBehind { dashedOutline(Brand.InkDeep, Radius.chip, inset = 3.dp) }
            .padding(horizontal = 14.dp, vertical = 10.dp),
        style = Type.Label, color = Brand.Ink,
    )
}

/** A number badge: a tilted Signal circle with an Ink number, for numbered steps. */
@Composable
fun StepBadge(number: Int, modifier: Modifier = Modifier) {
    Box(
        modifier
            .rotate(-6f)
            .size(40.dp)
            .drawBehind {
                drawCircle(Brand.Signal)
                drawCircle(Brand.Ink, radius = size.minDimension / 2 - Border.solid.toPx() / 2, style = Stroke(Border.solid.toPx()))
            }
            .clearAndSetSemantics {},
        contentAlignment = Alignment.Center,
    ) {
        Text(number.toString(), style = Type.CardHeading.copy(fontSize = with(LocalDensity.current) { 24.dp.toSp() }), color = Brand.Ink)
    }
}
