package com.stephensookra.pullover

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.semantics.clearAndSetSemantics

// The twelve state shapes from web/shared/render.ts (SHAPES), ported as they are: the same paths
// and numbers on the same 100 by 100 grid, in one colour (the tone accent). Strokes are 9 to 14
// units with round caps, so a shape reads at arm's length.

/** One drawing step on the 100 grid. `stroke` is the line width, or null for a filled part. */
sealed interface ShapePart {
    val stroke: Float?

    data class Circle(val cx: Float, val cy: Float, val r: Float, override val stroke: Float? = null,
        val dash: List<Float>? = null) : ShapePart
    data class Box(val x: Float, val y: Float, val w: Float, val h: Float, val rx: Float = 0f,
        override val stroke: Float? = null) : ShapePart
    /** An SVG path string, kept exactly as the dash has it. */
    data class Line(val d: String, override val stroke: Float? = null, val round: Boolean = true) : ShapePart
}

object StateShapes {
    /**
     * The pull-over arrow: one block arrow, mirrored for left. It shows the side to pull over to
     * (the side setting). It is not a bearing, and nothing may label or animate it as one:
     * docs/PREREG.md allows no direction arrow until a direction test passes.
     */
    const val ARROW = "M4 38h50V12l42 38-42 38V62H4z"

    private val frame = ShapePart.Box(6f, 6f, 88f, 88f, rx = 12f, stroke = 10f)

    fun parts(shape: StateShape): List<ShapePart> = when (shape) {
        StateShape.RING -> listOf(
            ShapePart.Circle(50f, 50f, 38f, stroke = 12f), ShapePart.Circle(50f, 50f, 9f),
        )
        StateShape.ARROW_RIGHT, StateShape.ARROW_LEFT -> listOf(ShapePart.Line(ARROW))
        StateShape.FADE -> listOf(ShapePart.Circle(50f, 50f, 38f, stroke = 12f, dash = listOf(20f, 14f)))
        StateShape.DIAMOND -> listOf(
            ShapePart.Line("M50 4l46 46-46 46L4 50z", stroke = 10f),
            ShapePart.Line("M50 30v24", stroke = 10f), ShapePart.Circle(50f, 69f, 6f),
        )
        StateShape.MUTE -> listOf(
            ShapePart.Box(36f, 10f, 28f, 46f, rx = 14f),
            ShapePart.Line("M22 46a28 28 0 0 0 56 0M50 74v16", stroke = 9f),
            ShapePart.Line("M12 12l76 76", stroke = 11f),
        )
        StateShape.HOLD -> listOf(
            frame, ShapePart.Box(30f, 28f, 14f, 44f), ShapePart.Box(56f, 28f, 14f, 44f),
        )
        StateShape.RESTART -> listOf(
            ShapePart.Line("M82 50a32 32 0 1 1-10-23", stroke = 11f), ShapePart.Line("M60 6l30 6-12 28z"),
        )
        StateShape.DOWN -> listOf(frame, ShapePart.Line("M30 30l40 40M70 30L30 70", stroke = 11f))
        StateShape.UNLINK -> listOf(
            ShapePart.Line("M6 50h28M66 50h28", stroke = 14f), ShapePart.Line("M58 22L42 78", stroke = 9f),
        )
        StateShape.ERROR -> listOf(
            ShapePart.Line("M50 8l44 80H6z", stroke = 10f),
            ShapePart.Line("M50 38v24", stroke = 10f), ShapePart.Circle(50f, 75f, 6f),
        )
        StateShape.DOTS -> listOf(
            ShapePart.Circle(18f, 50f, 10f), ShapePart.Circle(50f, 50f, 10f), ShapePart.Circle(82f, 50f, 10f),
        )
    }

    /** Left is the same arrow mirrored: translate(100 0) scale(-1 1) on the dash. */
    fun mirrored(shape: StateShape) = shape == StateShape.ARROW_LEFT
}

/**
 * Draws one state shape in one colour. It is hidden from TalkBack: the state word beside it says
 * the same thing, and the shape must never be read out as a direction.
 */
@Composable
fun StateShapeIcon(shape: StateShape, color: Color, modifier: Modifier = Modifier) {
    val parts = remember(shape) {
        StateShapes.parts(shape).map { part ->
            part to (part as? ShapePart.Line)?.let { PathParser().parsePathString(it.d).toPath() }
        }
    }
    Canvas(modifier.aspectRatio(1f).clearAndSetSemantics {}) {
        val unit = size.minDimension / 100f
        scale(unit, unit, pivot = Offset.Zero) {
            if (StateShapes.mirrored(shape)) {
                scale(-1f, 1f, pivot = Offset(50f, 50f)) { parts.forEach { (part, path) -> draw(part, path, color) } }
            } else {
                parts.forEach { (part, path) -> draw(part, path, color) }
            }
        }
    }
}

private fun DrawScope.draw(part: ShapePart, path: Path?, color: Color) {
    val style = part.stroke?.let { width ->
        val round = (part as? ShapePart.Line)?.round ?: false
        Stroke(
            width = width,
            cap = if (round) StrokeCap.Round else StrokeCap.Butt,
            join = if (round) StrokeJoin.Round else StrokeJoin.Miter,
            pathEffect = (part as? ShapePart.Circle)?.dash?.let { PathEffect.dashPathEffect(it.toFloatArray()) },
        )
    } ?: Fill
    when (part) {
        is ShapePart.Circle -> drawCircle(color, part.r, Offset(part.cx, part.cy), style = style)
        is ShapePart.Box -> drawRoundRect(
            color, Offset(part.x, part.y), Size(part.w, part.h), CornerRadius(part.rx, part.rx), style = style,
        )
        is ShapePart.Line -> drawPath(checkNotNull(path), color, style = style)
    }
}
