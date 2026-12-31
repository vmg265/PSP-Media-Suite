package io.github.vmg265.pspms.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import io.github.vmg265.pspms.R
import java.util.Calendar
import kotlin.math.sin

val Key = Color(0xFFFFCB05)
val Ink = Color(0xFF14120B)

/** The colours the console wears from January to December: name, hue and saturation. */
enum class WaveColour(val label: String, val hue: Float, val saturation: Float) {
    SILVER("Silver", 212f, .16f), YELLOW("Yellow", 46f, .90f), LIME("Lime", 84f, .62f), PINK("Pink", 338f, .62f),
    GREEN("Green", 146f, .62f), LAVENDER("Lavender", 262f, .44f), TURQUOISE("Turquoise", 180f, .72f), BLUE("Blue", 214f, .76f),
    PURPLE("Purple", 288f, .52f), GOLD("Gold", 34f, .90f), BRONZE("Bronze", 20f, .56f), RED("Red", 354f, .72f);

    companion object {
        /** The chosen colour, or the colour of the month. */
        fun of(name: String) = entries.firstOrNull { it.name.equals(name, true) } ?: entries[Calendar.getInstance().get(Calendar.MONTH)]
    }
}

/**
 * The colour of a hue with a given brightness to the eye. Yellow and blue of equal lightness look
 * nothing alike; matching luminance keeps white text readable on every month's colour.
 */
private fun shade(hue: Float, saturation: Float, wanted: Float): Color {
    var low = 0f
    var high = 1f
    repeat(18) {
        val middle = (low + high) / 2
        if (Color.hsl((hue + 360) % 360, saturation, middle).luminance() < wanted) low = middle else high = middle
    }
    return Color.hsl((hue + 360) % 360, saturation, low)
}

class WavePalette(colour: WaveColour) {
    val bright = shade(colour.hue + 8, colour.saturation, .125f)
    val middle = shade(colour.hue - 6, colour.saturation, .062f)
    val deep = shade(colour.hue - 18, colour.saturation * .9f, .016f)
    private fun lift(amount: Float) = lerp(middle, Color.White, amount)
    val surface = lift(.09f)
    val raised = lift(.13f)
    val line = lift(.2f)
    val muted = lift(.84f)
    val dock = lerp(deep, Color.Black, .25f)
    val dockRaised = lerp(dock, Color.White, .14f)
    val dockMuted = lerp(dock, Color.White, .7f)
    val good = Color(0xFFC3F7CF)
    val warn = Color(0xFFFFE19A)
    val bad = Color(0xFFFFCABF)
}

val LocalWave = staticCompositionLocalOf { WavePalette(WaveColour.RED) }
val wave: WavePalette @Composable get() = LocalWave.current

private val Figtree = FontFamily(
    Font(R.font.figtree_regular), Font(R.font.figtree_medium, FontWeight.Medium),
    Font(R.font.figtree_semibold, FontWeight.SemiBold), Font(R.font.figtree_bold, FontWeight.Bold),
)
private val Condensed = FontFamily(Font(R.font.barlow_condensed_bold, FontWeight.Bold))

private val Type = Typography().run {
    fun TextStyle.text(size: Int, weight: FontWeight) = copy(fontFamily = Figtree, fontSize = size.sp, fontWeight = weight, letterSpacing = 0.sp)
    fun TextStyle.display(size: Int) = copy(fontFamily = Condensed, fontSize = size.sp, lineHeight = size.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.sp)
    copy(
        displayLarge = displayLarge.display(50), displayMedium = displayMedium.display(38), displaySmall = displaySmall.display(25),
        headlineSmall = headlineSmall.text(20, FontWeight.Bold), titleLarge = titleLarge.text(18, FontWeight.Bold), titleMedium = titleMedium.text(15, FontWeight.SemiBold),
        titleSmall = titleSmall.text(14, FontWeight.SemiBold), bodyLarge = bodyLarge.text(16, FontWeight.Medium), bodyMedium = bodyMedium.text(14, FontWeight.Medium),
        bodySmall = bodySmall.text(13, FontWeight.Medium), labelLarge = labelLarge.text(15, FontWeight.SemiBold), labelMedium = labelMedium.text(13, FontWeight.SemiBold),
        labelSmall = labelSmall.text(12, FontWeight.Medium),
    )
}

@Composable
fun WaveTheme(colour: String, content: @Composable () -> Unit) {
    val palette = remember(colour) { WavePalette(WaveColour.of(colour)) }
    val scheme = darkColorScheme(
        primary = Key, onPrimary = Ink, primaryContainer = palette.raised, onPrimaryContainer = Color.White,
        secondary = Key, onSecondary = Ink, secondaryContainer = palette.line, onSecondaryContainer = Color.White, tertiary = Key, onTertiary = Ink,
        background = palette.middle, onBackground = Color.White, surface = palette.middle, onSurface = Color.White,
        surfaceVariant = palette.raised, onSurfaceVariant = palette.muted, surfaceContainerLowest = palette.surface, surfaceContainerLow = palette.surface,
        surfaceContainer = palette.surface, surfaceContainerHigh = palette.surface, surfaceContainerHighest = palette.raised,
        outline = palette.muted.copy(alpha = .55f), outlineVariant = palette.line, error = palette.bad, onError = Ink,
        inverseSurface = palette.dock, inverseOnSurface = Color.White, inversePrimary = Key,
    )
    CompositionLocalProvider(LocalWave provides palette) { MaterialTheme(colorScheme = scheme, typography = Type, content = content) }
}

/** The PSP menu's ribbons over the month's colour. */
fun DrawScope.drawWave(palette: WavePalette, phase: Float = .6f, level: Float = .62f, strength: Float = .8f) {
    drawRect(Brush.linearGradient(0f to palette.bright, .5f to palette.middle, 1f to palette.deep, start = Offset.Zero, end = Offset(size.width, size.height)))
    val reach = minOf(size.height, size.width * 1.1f)
    val steps = 60
    for (n in 0..3) {
        val path = Path()
        val lower = ArrayList<Offset>(steps + 1)
        for (i in 0..steps) {
            val t = i / steps.toFloat()
            val x = t * size.width
            val y = size.height * level + reach * (.055f * n + .13f * sin(t * 4.4f + phase + n * .8f))
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
            lower += Offset(x, y + reach * (.045f + .08f * sin(t * 3f - phase * .7f + n * 1.5f)))
        }
        lower.asReversed().forEach { path.lineTo(it.x, it.y) }
        path.close()
        val shine = Color.White.copy(alpha = (44 - 8 * n) / 255f * strength)
        drawPath(path, Brush.horizontalGradient(0f to Color.Transparent, .35f + .12f * n to shine, 1f to Color.White.copy(alpha = .024f)))
    }
}

@Composable
fun WaveBackground() {
    val palette = wave
    Canvas(Modifier.fillMaxSize()) { drawWave(palette) }
}
