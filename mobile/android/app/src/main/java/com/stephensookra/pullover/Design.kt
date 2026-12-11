package com.stephensookra.pullover

import android.database.ContentObserver
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.PlatformTextStyle
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp

// The shared design reference (web/DESIGN.md) as named values. The web code is the working copy;
// these are the app values from its tables. The iPhone app carries the same values.
//
// Two colour systems, on purpose:
//   Brand colours  screens that are not the warning screen (pairing, drive log, settings).
//   State colours  the warning screen only (StatePalette). Brand colours never appear inside it.
// Dynamic colour is never used: a state colour must look the same on every phone.

/** Brand colours (DESIGN.md 1.1). Text is Ink on light grounds and Paper on dark grounds, nothing else. */
object Brand {
    val Signal = Color(0xFFFFD400)
    val Ink = Color(0xFF0A1633)
    val InkDeep = Color(0xFF06102A)
    val Paper = Color(0xFFFBF7EA)
    val White = Color(0xFFFFFFFF)
    val Red = Color(0xFFFF4B3E)
    val Amber = Color(0xFFFF9A1F)
    val Sky = Color(0xFF5CC8FF)
    val Blue = Color(0xFF2443D6)
}

/** The brand colours by role, for light and dark mode. */
@Immutable
data class BrandTheme(val dark: Boolean) {
    /** The page ground. */
    val ground get() = if (dark) Brand.InkDeep else Brand.Paper
    /** The hero sheet at the top of a screen. */
    val sheet get() = if (dark) Brand.Ink else Brand.Signal
    /** Text on the ground, the sheet and on cards. */
    val text get() = if (dark) Brand.Paper else Brand.Ink
    /** Card ground. */
    val card get() = if (dark) Brand.Ink else Brand.White
    /** Borders: Ink on light grounds, Paper on dark grounds. */
    val border get() = if (dark) Brand.Paper else Brand.Ink
    /** Hard shadows: Ink deep at 34%, black at 45% on dark grounds. */
    val shadow get() = if (dark) Color.Black.copy(alpha = 0.45f) else Brand.InkDeep.copy(alpha = 0.34f)
    /** Focus ring and control tint: Blue on Paper and White, Signal on dark. */
    val focus get() = if (dark) Brand.Signal else Brand.Blue
    /** The primary button: Ink on light grounds, Signal on dark grounds. */
    val primary get() = if (dark) Brand.Signal else Brand.Ink
    val onPrimary get() = if (dark) Brand.Ink else Brand.Paper
}

val LocalBrand = staticCompositionLocalOf { BrandTheme(dark = false) }

/** Spacing steps in dp: 4, 8, 12, 16, 24, 32, 48, 64, 96. */
object Space {
    val s4 = 4.dp
    val s8 = 8.dp
    val s12 = 12.dp
    val s16 = 16.dp
    val s24 = 24.dp
    val s32 = 32.dp
    val s48 = 48.dp
    val s64 = 64.dp
    val s96 = 96.dp

    /** Page side padding on a phone. */
    val page = 20.dp
    /** Gap between cards. */
    val cardGap = 16.dp
    /** Card inner padding. */
    val cardPad = 20.dp
    /** Smallest tap target. */
    val tap = 48.dp
    /** Tap target for anything used while the car moves. */
    val tapDriving = 64.dp
}

object Radius {
    val chip = 8.dp
    val button = 14.dp
    val card = 16.dp
    /** Depth of the bowl-curved bottom edge of a sheet. */
    val bowl = 40.dp
}

object Border {
    /** Solid border. */
    val solid = 3.dp
    /** Dashed border for "not here yet" and placeholder marks. */
    val dashed = 2.5.dp
    val dashOn = 7.dp
    val dashOff = 5.dp
}

/** Hard shadows with no blur, like a sticker lifted off paper. */
object HardShadow {
    val restX = 6.4.dp
    val restY = 8.8.dp
    val pressedX = 1.6.dp
    val pressedY = 2.2.dp
    /** How far the element itself moves when pressed. */
    val pressedMoveX = 3.2.dp
    val pressedMoveY = 4.5.dp
}

/**
 * Motion tokens (DESIGN.md section 4). Motion lives on screens that are not the warning screen.
 * Compose scales every duration by the system animator duration scale, so with "Remove animations"
 * on, none of these run.
 */
object Motion {
    const val PRESS_MS = 160
    const val ENTRANCE_MS = 800
    const val ENTRANCE_STAGGER_MS = 80
    val entranceOffset = 48.dp

    /** Quart out: things arriving. */
    val EaseOut = CubicBezierEasing(0.165f, 0.84f, 0.44f, 1f)
    /** Quart in-out: curtain layers. */
    val EaseInOut = CubicBezierEasing(0.77f, 0f, 0.175f, 1f)
}

/** Barlow Condensed 800: display, always upper case. SIL OFL 1.1, see assets/licenses. */
val DisplayFamily = FontFamily(Font(R.font.barlow_condensed_extrabold, FontWeight.ExtraBold))

@OptIn(ExperimentalTextApi::class)
private fun interTight(weight: FontWeight) = Font(
    R.font.inter_tight, weight,
    variationSettings = FontVariation.Settings(FontVariation.weight(weight.weight)),
)

/** Inter Tight (variable `wght` axis) at the four weights the design uses. SIL OFL 1.1. */
val BodyFamily = FontFamily(
    interTight(FontWeight.Normal), interTight(FontWeight.SemiBold),
    interTight(FontWeight.Bold), interTight(FontWeight.ExtraBold),
)

private val tight = LineHeightStyle(LineHeightStyle.Alignment.Center, LineHeightStyle.Trim.None)
private val noPadding = PlatformTextStyle(includeFontPadding = false)

private fun display(size: Int, lineHeight: Float = 0.95f, tracking: Float = 0f) = TextStyle(
    fontFamily = DisplayFamily, fontWeight = FontWeight.ExtraBold, fontSize = size.sp,
    lineHeight = lineHeight.em, letterSpacing = tracking.em, platformStyle = noPadding, lineHeightStyle = tight,
)

private fun body(size: Int, weight: FontWeight, lineHeight: Float = 1.4f, tracking: Float = 0f) = TextStyle(
    fontFamily = BodyFamily, fontWeight = weight, fontSize = size.sp, lineHeight = lineHeight.em,
    letterSpacing = tracking.em, platformStyle = noPadding, lineHeightStyle = tight,
    fontFeatureSettings = "tnum",
)

/** The app type scale (DESIGN.md section 2). Sizes are sp, so every style grows with the font scale. */
object Type {
    val DisplayL = display(56)
    val DisplayM = display(40)
    val DisplayS = display(28)
    val CardHeading = display(24)
    val Button = display(22, lineHeight = 1f, tracking = 0.02f)
    val Lede = body(20, FontWeight.SemiBold, lineHeight = 1.22f)
    val Body = body(17, FontWeight.Normal)
    val BodyStrong = body(17, FontWeight.Bold)
    val Small = body(15, FontWeight.SemiBold, lineHeight = 1.3f)
    val Label = body(13, FontWeight.ExtraBold, lineHeight = 1.2f, tracking = 0.04f)
}

/** The scale mapped onto Material 3 roles, so stock components pick up the brand type. */
private val MaterialType = Typography(
    displayLarge = Type.DisplayL, displayMedium = Type.DisplayM, displaySmall = Type.DisplayS,
    headlineLarge = Type.DisplayM, headlineMedium = Type.DisplayS, headlineSmall = Type.CardHeading,
    titleLarge = Type.CardHeading, titleMedium = Type.Lede, titleSmall = Type.BodyStrong,
    bodyLarge = Type.Body, bodyMedium = Type.Small, bodySmall = Type.Small,
    labelLarge = Type.Button, labelMedium = Type.Label, labelSmall = Type.Label,
)

private val MaterialShapes = Shapes(
    extraSmall = RoundedCornerShape(Radius.chip), small = RoundedCornerShape(Radius.chip),
    medium = RoundedCornerShape(Radius.button), large = RoundedCornerShape(Radius.card),
    extraLarge = RoundedCornerShape(Radius.card),
)

private fun materialColors(brand: BrandTheme): ColorScheme {
    val base = if (brand.dark) darkColorScheme() else lightColorScheme()
    return base.copy(
        primary = brand.primary, onPrimary = brand.onPrimary,
        primaryContainer = Brand.Signal, onPrimaryContainer = Brand.Ink,
        secondary = brand.text, onSecondary = brand.ground,
        secondaryContainer = Brand.Signal, onSecondaryContainer = Brand.Ink,
        tertiary = brand.focus, onTertiary = if (brand.dark) Brand.Ink else Brand.Paper,
        background = brand.ground, onBackground = brand.text,
        surface = brand.ground, onSurface = brand.text,
        surfaceVariant = brand.card, onSurfaceVariant = brand.text,
        surfaceContainerLowest = brand.card, surfaceContainerLow = brand.card,
        surfaceContainer = brand.card, surfaceContainerHigh = brand.card, surfaceContainerHighest = brand.card,
        outline = brand.border, outlineVariant = brand.border,
        error = brand.text, onError = brand.ground,
        scrim = Brand.InkDeep,
    )
}

@Composable
fun PullOverTheme(content: @Composable () -> Unit) {
    val brand = BrandTheme(isSystemInDarkTheme())
    CompositionLocalProvider(LocalBrand provides brand) {
        MaterialTheme(
            colorScheme = materialColors(brand), typography = MaterialType, shapes = MaterialShapes,
            content = content,
        )
    }
}

/**
 * State colours for the warning screen (DESIGN.md section 1.2; working copy web/shared/dash-view.css).
 * Night is the default in a car and follows dark mode; day follows light mode. Colour is never the
 * only cue: every state also has its own word and its own shape.
 */
@Immutable
data class StatePalette(
    val ground: Color,
    val text: Color,
    /** The shape and the frame. */
    val accent: Color,
    val muted: Color,
    val chipGround: Color,
    val chipText: Color,
    /** A solid frame in the accent colour (caution and fault). */
    val frame: Boolean = false,
    /** Diagonal stripes over the ground (fault only). */
    val stripe: Color? = null,
) {
    /** True when the ground is light, so the system bars need dark icons. */
    val lightGround get() = ground == DayGround || ground == DayLink

    companion object {
        /** The alert ground. Not the brand Red, which is too light for white text. */
        val AlertRed = Color(0xFFA80018)
        private val NightGround = Color(0xFF070B14)
        private val NightText = Color(0xFFF6F2E4)
        private val DayGround = Color(0xFFF6F2E4)
        private val DayText = Color(0xFF0A1020)
        private val DayLink = Color(0xFFC3C7CF)

        fun of(tone: Tone, night: Boolean): StatePalette = when (tone) {
            // The alert is the same in both themes. SIREN always looks the same.
            Tone.ALERT -> StatePalette(
                ground = AlertRed, text = Color.White, accent = Color.White, muted = Color(0xFFFFE3E6),
                chipGround = if (night) NightText else Color.White,
                chipText = if (night) NightGround else DayText,
            )
            Tone.LINK -> if (night) {
                StatePalette(
                    ground = Color(0xFF3B4049), text = Color(0xFFEEF0F3), accent = Color(0xFFEEF0F3),
                    muted = Color(0xFFD3D7DE), chipGround = NightText, chipText = NightGround,
                )
            } else {
                StatePalette(
                    ground = DayLink, text = Color(0xFF10141C), accent = Color(0xFF10141C),
                    muted = Color(0xFF262C38), chipGround = DayText, chipText = DayGround,
                )
            }
            Tone.CALM, Tone.CAUTION, Tone.FAULT -> StatePalette(
                ground = if (night) NightGround else DayGround,
                text = if (night) NightText else DayText,
                accent = when (tone) {
                    Tone.CAUTION -> if (night) Color(0xFFFFC533) else Color(0xFF8A5200)
                    Tone.FAULT -> if (night) Color(0xFFFF9DB0) else Color(0xFF8F1238)
                    else -> if (night) Color(0xFF45E0A0) else Color(0xFF0A6B47)
                },
                muted = if (night) Color(0xFFB4BCCB) else Color(0xFF3D4558),
                chipGround = if (night) NightText else DayText,
                chipText = if (night) NightGround else DayGround,
                frame = tone != Tone.CALM,
                stripe = when {
                    tone != Tone.FAULT -> null
                    night -> Color.White.copy(alpha = 0.06f)
                    else -> DayText.copy(alpha = 0.07f)
                },
            )
        }
    }
}

/**
 * True when the system "Remove animations" setting is on (animator duration scale 0). The alert
 * frame then stays solid and no entrance runs.
 */
@Composable
fun rememberReduceMotion(): Boolean {
    val resolver = LocalContext.current.contentResolver
    fun read() = Settings.Global.getFloat(resolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
    var reduce by remember { mutableStateOf(read()) }
    DisposableEffect(resolver) {
        val observer = object : ContentObserver(Handler(Looper.getMainLooper())) {
            override fun onChange(selfChange: Boolean) {
                reduce = read()
            }
        }
        resolver.registerContentObserver(
            Settings.Global.getUriFor(Settings.Global.ANIMATOR_DURATION_SCALE), false, observer,
        )
        reduce = read()
        onDispose { resolver.unregisterContentObserver(observer) }
    }
    return reduce
}
