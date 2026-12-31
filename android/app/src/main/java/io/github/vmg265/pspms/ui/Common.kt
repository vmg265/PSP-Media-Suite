package io.github.vmg265.pspms.ui

import android.graphics.Bitmap
import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.Kind

val Kind.icon get() = when (this) { Kind.AUDIO -> R.drawable.ic_music; Kind.VIDEO -> R.drawable.ic_film; Kind.PHOTO -> R.drawable.ic_image }
fun Kind.count(n: Int) = "$n " + when (this) {
    Kind.AUDIO -> if (n == 1) "song" else "songs"
    Kind.VIDEO -> if (n == 1) "video" else "videos"
    Kind.PHOTO -> if (n == 1) "photo" else "photos"
}

/** Side margin shared by every page, so their edges line up. */
val Edge = 20.dp

@Composable
fun Glyph(@DrawableRes icon: Int, description: String? = null, size: Dp = 20.dp, tint: Color = LocalContentColor.current) =
    Icon(painterResource(icon), description, Modifier.size(size), tint)

@Composable
fun GlyphButton(@DrawableRes icon: Int, description: String, enabled: Boolean = true, tint: Color = Color.White, onClick: () -> Unit) =
    IconButton(onClick, enabled = enabled) { Glyph(icon, description, 21.dp, if (enabled) tint else tint.copy(alpha = .4f)) }

/** The one yellow button for what comes next. */
@Composable
fun MainButton(text: String, @DrawableRes icon: Int? = null, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) = Button(
    onClick, modifier.heightIn(min = 48.dp), enabled, contentPadding = PaddingValues(horizontal = 20.dp),
    colors = ButtonDefaults.buttonColors(disabledContainerColor = wave.raised, disabledContentColor = wave.muted.copy(alpha = .7f)),
) { ButtonText(text, icon) }

@Composable
fun QuietButton(text: String, @DrawableRes icon: Int? = null, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) = Button(
    onClick, modifier.heightIn(min = 48.dp), enabled, contentPadding = PaddingValues(horizontal = 16.dp),
    colors = ButtonDefaults.buttonColors(wave.raised, Color.White, wave.surface, wave.muted.copy(alpha = .6f)),
) { ButtonText(text, icon) }

@Composable
private fun ButtonText(text: String, icon: Int?) {
    icon?.let { Glyph(it, size = 18.dp); Spacer(Modifier.width(8.dp)) }
    Text(text, style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
}

@Composable
fun Picture(bitmap: Bitmap?, @DrawableRes placeholder: Int, modifier: Modifier, ground: Color = wave.raised, corner: Dp = 5.dp, iconSize: Dp = 26.dp) {
    Box(modifier.clip(RoundedCornerShape(corner)).background(ground), Alignment.Center) {
        if (bitmap != null) Image(remember(bitmap) { bitmap.asImageBitmap() }, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Glyph(placeholder, size = iconSize, tint = wave.muted)
    }
}

/** True on a phone on its side, where height is precious. */
@Composable
fun isShort() = LocalConfiguration.current.screenHeightDp < 480

@Composable
fun PageTitle(title: String, about: String = "", actions: @Composable () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(start = Edge, end = 8.dp, top = if (isShort()) 0.dp else 4.dp, bottom = if (isShort()) 4.dp else 10.dp).heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, Modifier.semantics { heading() }, style = if (isShort()) MaterialTheme.typography.displayMedium else MaterialTheme.typography.displayLarge, maxLines = 1)
        Text(about, Modifier.weight(1f).padding(horizontal = 12.dp), wave.muted, style = MaterialTheme.typography.bodySmall)
        actions()
    }
}

@Composable
fun Panel(title: String? = null, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(wave.surface).padding(16.dp), Arrangement.spacedBy(10.dp)) {
        title?.let { Text(it, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge) }
        content()
    }
}

@Composable
fun Note(text: String, modifier: Modifier = Modifier) = Text(text, modifier, wave.muted, style = MaterialTheme.typography.bodyMedium)

@Composable
fun Empty(@DrawableRes icon: Int, title: String, text: String, modifier: Modifier = Modifier, action: @Composable () -> Unit = {}) {
    Column(modifier.fillMaxSize().padding(32.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Glyph(icon, size = 42.dp, tint = wave.muted)
        Text(title, Modifier.padding(top = 16.dp, bottom = 6.dp), style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        Text(text, Modifier.widthIn(max = 340.dp).padding(bottom = 18.dp), wave.muted, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
        action()
    }
}

/** A setting with a value that opens a menu of choices. */
@Composable
fun <T> Choice(label: String, options: List<Pair<T, String>>, selected: T, onPick: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        Row(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable { open = true }.heightIn(min = 48.dp).padding(vertical = 6.dp),
            Arrangement.SpaceBetween, Alignment.CenterVertically,
        ) {
            Text(label, Modifier.weight(1f).padding(end = 12.dp), style = MaterialTheme.typography.bodyLarge)
            Text(options.firstOrNull { it.first == selected }?.second.orEmpty(), Modifier.widthIn(max = 190.dp), wave.muted, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.End)
            Spacer(Modifier.width(6.dp))
            Glyph(R.drawable.ic_chevron_down, size = 16.dp, tint = wave.muted)
        }
        Box(Modifier.align(Alignment.BottomEnd)) {
            DropdownMenu(open, { open = false }) {
                options.forEach { (value, text) ->
                    DropdownMenuItem({ Text(text) }, { open = false; onPick(value) }, trailingIcon = { if (value == selected) Glyph(R.drawable.ic_check, size = 18.dp, tint = Key) })
                }
            }
        }
    }
}

@Composable
fun Confirm(title: String, text: String, action: String, onDismiss: () -> Unit, onConfirm: () -> Unit) = AlertDialog(
    onDismiss, { TextButton({ onDismiss(); onConfirm() }) { Text(action) } }, dismissButton = { TextButton(onDismiss) { Text("Cancel", color = Color.White) } },
    title = { Text(title, style = MaterialTheme.typography.titleLarge) }, text = { Text(text, style = MaterialTheme.typography.bodyMedium) },
)

@Composable
fun AskText(title: String, action: String, start: String = "", onDismiss: () -> Unit, onDone: (String) -> Unit) {
    var text by remember { mutableStateOf(start) }
    AlertDialog(
        onDismiss, { TextButton({ onDismiss(); onDone(text.trim()) }, enabled = text.isNotBlank()) { Text(action) } },
        dismissButton = { TextButton(onDismiss) { Text("Cancel", color = Color.White) } }, title = { Text(title, style = MaterialTheme.typography.titleLarge) },
        text = { OutlinedTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("Name") }) },
    )
}
