package io.github.vmg265.pspms.ui

import android.graphics.Bitmap
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.AppModel
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.VideoFit
import io.github.vmg265.pspms.media.VideoQuality
import io.github.vmg265.pspms.media.formatSize
import io.github.vmg265.pspms.media.formatTime
import io.github.vmg265.pspms.transfer.Item
import io.github.vmg265.pspms.transfer.Status

/** The bar along the bottom: the PSP, the queue, and Sync. */
@Composable
fun Dock(model: AppModel, onConnect: () -> Unit, onQueue: () -> Unit) {
    val psp by model.psp.collectAsStateWithLifecycle()
    val connecting by model.connecting.collectAsStateWithLifecycle()
    val items by model.engine.items.collectAsStateWithLifecycle()
    val running by model.engine.running.collectAsStateWithLifecycle()
    val waiting = items.count { it.status == Status.QUEUED }
    val failed = items.count { it.status == Status.FAILED }
    val left = items.count { !it.finished }

    Column(Modifier.fillMaxWidth().background(wave.dock).navigationBarsPadding()) {
        if (running) {
            val total = items.sumOf { (if (it.finished || it.status == Status.FAILED) 1f else it.progress).toDouble() }.toFloat() / items.size.coerceAtLeast(1)
            LinearProgressIndicator({ total }, Modifier.fillMaxWidth().height(4.dp), color = Key, trackColor = wave.dockRaised, gapSize = 0.dp, drawStopIndicator = {})
        } else Spacer(Modifier.height(4.dp))
        Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, top = if (isShort()) 2.dp else 6.dp, bottom = if (isShort()) 4.dp else 10.dp), Arrangement.spacedBy(6.dp), Alignment.CenterVertically) {
            val short = isShort()
            Box(Modifier.weight(1f, fill = !short).then(if (short) Modifier.width(300.dp) else Modifier).height(if (short) 52.dp else 64.dp).clip(RoundedCornerShape(12.dp)).clickable(onClickLabel = "Choose how to connect", onClick = onConnect)) {
                WavePiece(moving = running)
                Column(Modifier.padding(horizontal = 12.dp).align(Alignment.CenterStart)) {
                    val current = psp
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(current?.storage?.name ?: "No PSP", Modifier.weight(1f, false), style = MaterialTheme.typography.displaySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Glyph(R.drawable.ic_chevron_up, size = 16.dp)
                    }
                    Text(connecting ?: if (current == null) "Tap to connect" else current.space?.let { "${formatSize(it.free)} free" } ?: "Connected", style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                psp?.space?.takeIf { it.total > 0 }?.let { 1f - it.free.toFloat() / it.total }?.let { used ->
                    LinearProgressIndicator({ used }, Modifier.fillMaxWidth().align(Alignment.BottomCenter).height(4.dp), color = Key, trackColor = Color.Black.copy(alpha = .4f), gapSize = 0.dp, drawStopIndicator = {})
                }
            }
            if (short) Spacer(Modifier.weight(1f))
            TextButton(onQueue, enabled = items.isNotEmpty()) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("$left", color = if (items.isEmpty()) wave.dockMuted else Color.White, style = MaterialTheme.typography.displaySmall)
                    Text(if (failed > 0 && !running) "$failed failed" else "in queue", color = if (failed > 0 && !running) wave.bad else wave.dockMuted, style = MaterialTheme.typography.labelSmall)
                }
            }
            when {
                running -> MainButton("Stop", R.drawable.ic_square, Modifier.height(if (short) 48.dp else 54.dp)) { model.engine.stop() }
                waiting == 0 && failed > 0 -> MainButton("Try again", R.drawable.ic_rotate_ccw, Modifier.height(if (short) 48.dp else 54.dp), psp != null) { model.sync() }
                else -> MainButton("Sync", R.drawable.ic_refresh_cw, Modifier.height(if (short) 48.dp else 54.dp), psp != null && waiting > 0) { model.sync() }
            }
        }
    }
}

/** A piece of wave that moves only while something is being copied. */
@Composable
private fun WavePiece(moving: Boolean) {
    val palette = wave
    // Reading the phase only while drawing means each frame repaints this canvas and nothing else.
    val phase = if (moving) rememberInfiniteTransition(label = "wave").animateFloat(0f, 62.83f, infiniteRepeatable(tween(72_000, easing = LinearEasing)), label = "phase") else null
    Canvas(Modifier.fillMaxSize()) { drawWave(palette, phase?.value ?: .6f, .5f, 1.7f) }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun QueueSheet(model: AppModel, onClose: () -> Unit) {
    val items by model.engine.items.collectAsStateWithLifecycle()
    ModalBottomSheet(onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = wave.middle) {
        Column(Modifier.navigationBarsPadding()) {
            Row(Modifier.fillMaxWidth().padding(start = Edge, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Queue", Modifier.weight(1f), style = MaterialTheme.typography.displayMedium)
                if (items.any { it.finished }) TextButton({ model.engine.clear(finishedOnly = true) }) { Text("Clear finished", color = Color.White) }
                TextButton({ model.engine.clear(); if (model.engine.items.value.isEmpty()) onClose() }) { Text("Clear all", color = Color.White) }
            }
            LazyColumn(Modifier.weight(1f, fill = false).padding(top = 6.dp)) { items(items, key = { it.id }) { QueueRow(model, it) } }
            if (items.isEmpty()) Note("Nothing queued.", Modifier.padding(Edge))
        }
    }
}

@Composable
private fun QueueRow(model: AppModel, item: Item) {
    val settings by model.settings.collectAsStateWithLifecycle()
    val picture by produceState<Bitmap?>(null, item.id) { value = model.picture(item) }
    var menu by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().padding(start = Edge, end = 6.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Picture(picture, if (item.isPlaylist) R.drawable.ic_list_music else item.kind.icon, Modifier.size(52.dp), iconSize = 22.dp)
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text(item.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                when (item.status) {
                    Status.DONE -> "Copied"
                    Status.SKIPPED -> "Already on the PSP"
                    Status.FAILED -> item.error
                    Status.WORKING -> listOf(item.step, item.stage.label).filter { it.isNotEmpty() }.joinToString(": ")
                    Status.QUEUED -> listOfNotNull(
                        when (item.kind) { Kind.AUDIO -> "Music"; Kind.VIDEO -> "Video"; Kind.PHOTO -> "Photo" } + if (item.isPlaylist) " playlist" else "",
                        if (item.isPlaylist) "${item.count} items".takeIf { item.count > 0 } else formatTime(item.seconds).takeIf { it.isNotEmpty() },
                        (item.quality ?: settings.quality).label.takeIf { item.kind == Kind.VIDEO },
                    ).joinToString("  •  ")
                },
                color = if (item.status == Status.FAILED) wave.bad else wave.muted, style = MaterialTheme.typography.bodySmall,
            )
            if (item.status == Status.WORKING) LinearProgressIndicator({ item.progress }, Modifier.fillMaxWidth().padding(top = 6.dp).height(4.dp), trackColor = wave.raised, gapSize = 0.dp, drawStopIndicator = {})
        }
        if (item.finished) Glyph(R.drawable.ic_circle_check, tint = wave.good)
        Box {
            GlyphButton(R.drawable.ic_ellipsis, "Options for ${item.title}") { menu = true }
            DropdownMenu(menu, { menu = false }) {
                fun pick(action: () -> Unit) { menu = false; action() }
                if (item.status == Status.FAILED) DropdownMenuItem({ Text("Try again") }, { pick { model.engine.retry(item.id) } })
                if (item.kind == Kind.VIDEO && item.status in setOf(Status.QUEUED, Status.FAILED)) {
                    VideoQuality.entries.forEach { q -> DropdownMenuItem({ Text("${q.label} (${q.video} kbps)") }, { pick { model.engine.configure(item.id, quality = q) } }, trailingIcon = { if ((item.quality ?: settings.quality) == q) Glyph(R.drawable.ic_check, size = 18.dp, tint = Key) }) }
                    HorizontalDivider()
                    VideoFit.entries.forEach { f -> DropdownMenuItem({ Text(f.label) }, { pick { model.engine.configure(item.id, fit = f) } }, trailingIcon = { if ((item.fit ?: settings.fit) == f) Glyph(R.drawable.ic_check, size = 18.dp, tint = Key) }) }
                    HorizontalDivider()
                }
                if (item.status == Status.QUEUED) DropdownMenuItem({ Text("Move to top") }, { pick { model.engine.moveToTop(item.id) } })
                DropdownMenuItem({ Text(if (item.status == Status.WORKING) "Stop and remove" else "Remove") }, { pick { model.engine.remove(item.id) } })
            }
        }
    }
    HorizontalDivider(Modifier.padding(horizontal = Edge), color = wave.line.copy(alpha = .6f))
}
