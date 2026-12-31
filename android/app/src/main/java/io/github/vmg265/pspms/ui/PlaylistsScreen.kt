package io.github.vmg265.pspms.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.AppModel
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.MediaFile
import io.github.vmg265.pspms.media.Playlists
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PlaylistsScreen(model: AppModel, onConnect: () -> Unit) {
    val psp by model.psp.collectAsStateWithLifecycle()
    val changes by model.playlistChanges.collectAsStateWithLifecycle()
    var kind by rememberSaveable { mutableStateOf(Kind.AUDIO) }
    var opened by rememberSaveable { mutableStateOf<String?>(null) }
    var names by remember { mutableStateOf<List<String>?>(null) }
    var naming by remember { mutableStateOf(false) }
    LaunchedEffect(psp?.storage, kind, changes) { names = model.readPlaylists { it.playlists.names(kind) }.orEmpty() }
    BackHandler(opened != null) { opened = null }

    if (psp == null) {
        Column(Modifier.fillMaxSize()) {
            PageTitle("Playlists")
            Empty(R.drawable.ic_usb, "Connect your PSP", "Your playlists show up here.") { MainButton("Connect", onClick = onConnect) }
        }
        return
    }
    opened?.takeIf { names == null || it in names!! }?.let { name ->
        PlaylistDetail(model, kind, name, changes, { opened = null }) { opened = it }
        return
    }
    Column(Modifier.fillMaxSize()) {
        PageTitle("Playlists") { GlyphButton(R.drawable.ic_plus, "New playlist") { naming = true } }
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(horizontal = Edge)) {
            listOf(Kind.AUDIO to "Music", Kind.VIDEO to "Video").forEachIndexed { n, (value, text) ->
                SegmentedButton(kind == value, { kind = value; names = null }, SegmentedButtonDefaults.itemShape(n, 2), icon = {},
                    colors = SegmentedButtonDefaults.colors(activeContainerColor = Key, activeContentColor = Ink, inactiveContainerColor = wave.surface)) { Text(text) }
            }
        }
        val list = names ?: return@Column
        if (list.isEmpty()) Empty(R.drawable.ic_list_music, "No playlists yet", "Make one here, or share a YouTube playlist to this app to copy all of it.")
        else LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = 10.dp)) {
            items(list, key = { it }) { name ->
                Row(Modifier.fillMaxWidth().clickable { opened = name }.heightIn(min = 60.dp).padding(horizontal = Edge), verticalAlignment = Alignment.CenterVertically) {
                    Glyph(R.drawable.ic_list_music, size = 22.dp, tint = wave.muted)
                    Text(name, Modifier.padding(start = 16.dp), style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                HorizontalDivider(Modifier.padding(horizontal = Edge), color = wave.line.copy(alpha = .6f))
            }
        }
    }
    if (naming) AskText("New playlist", "Create", onDismiss = { naming = false }) { name -> model.editPlaylists { it.playlists.create(kind, name) } }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PlaylistDetail(model: AppModel, kind: Kind, name: String, changes: Int, onBack: () -> Unit, onRenamed: (String) -> Unit) {
    val shelves by model.shelves.collectAsStateWithLifecycle()
    val shelf = shelves.getValue(kind)
    var lines by remember(name) { mutableStateOf<List<String>?>(null) }
    var renaming by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    var adding by remember { mutableStateOf(false) }
    LaunchedEffect(name, changes) { lines = model.readPlaylists { it.playlists.read(kind, name) }.orEmpty() }
    val entries = remember(lines, shelf) { Playlists.resolve(lines.orEmpty(), shelf.files) }
    fun save(new: List<String>) { lines = new; model.editPlaylists { it.playlists.write(kind, name, new) } }
    fun swap(a: Int, b: Int) = save(lines!!.toMutableList().apply { this[a] = this[b].also { this[b] = this[a] } })

    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(start = Edge, end = 8.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(name, style = MaterialTheme.typography.displayMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                val missing = if (shelf.loading) 0 else entries.count { it.second == null }
                Note(kind.count(entries.size) + if (missing > 0) ", $missing missing" else "")
            }
            GlyphButton(R.drawable.ic_pencil, "Rename playlist") { renaming = true }
            GlyphButton(R.drawable.ic_trash_2, "Delete playlist") { deleting = true }
            GlyphButton(R.drawable.ic_x, "Close", onClick = onBack)
        }
        MainButton("Add ${kind.count(2).substringAfter(' ')}", R.drawable.ic_plus, Modifier.padding(horizontal = Edge, vertical = 12.dp)) { adding = true }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
            itemsIndexed(entries) { n, (line, file) ->
                val gone = file == null && !shelf.loading
                Row(Modifier.fillMaxWidth().padding(start = Edge, end = 8.dp).heightIn(min = 54.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(file?.title ?: line.substringAfterLast('\\').substringAfterLast('/').substringBeforeLast('.'), color = if (gone) wave.warn else Color.White,
                            style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        if (gone) Text("Not on the PSP any more", color = wave.warn, style = MaterialTheme.typography.labelSmall)
                    }
                    GlyphButton(R.drawable.ic_arrow_up, "Move up", n > 0) { swap(n, n - 1) }
                    GlyphButton(R.drawable.ic_arrow_down, "Move down", n < entries.lastIndex) { swap(n, n + 1) }
                    GlyphButton(R.drawable.ic_x, "Remove from playlist") { save(lines!!.filterIndexed { i, _ -> i != n }) }
                }
            }
        }
    }
    if (renaming) AskText("Rename playlist", "Rename", name, { renaming = false }) { new ->
        model.editPlaylists { library -> library.playlists.rename(kind, name, new).also { model.scope.launchMain { onRenamed(it) } } }
    }
    if (deleting) Confirm("Delete “$name”?", "The ${kind.count(2).substringAfter(' ')} in it stay on the PSP.", "Delete", { deleting = false }) { onBack(); model.editPlaylists { it.playlists.delete(kind, name) } }
    if (adding) Picker(kind, shelf.files.filter { file -> entries.none { it.second == file } }, { adding = false }) { picked -> save(lines.orEmpty() + picked.map { Playlists.line(it.path) }) }
}

private fun kotlinx.coroutines.CoroutineScope.launchMain(work: () -> Unit) { launch(kotlinx.coroutines.Dispatchers.Main) { work() } }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Picker(kind: Kind, files: List<MediaFile>, onClose: () -> Unit, onAdd: (List<MediaFile>) -> Unit) {
    var picked by remember { mutableStateOf(setOf<MediaFile>()) }
    ModalBottomSheet(onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = wave.middle) {
        Column(Modifier.navigationBarsPadding()) {
            Row(Modifier.fillMaxWidth().padding(start = Edge, end = Edge, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Add ${kind.count(2).substringAfter(' ')}", Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
                MainButton(if (picked.isEmpty()) "Add" else "Add ${picked.size}", enabled = picked.isNotEmpty()) { onAdd(files.filter { it in picked }); onClose() }
            }
            if (files.isEmpty()) Note("Everything is already in this playlist.", Modifier.padding(Edge))
            LazyColumn(Modifier.weight(1f, fill = false)) {
                items(files, key = { it.path }) { file ->
                    fun toggle() { picked = if (file in picked) picked - file else picked + file }
                    Row(Modifier.fillMaxWidth().clickable(onClick = ::toggle).heightIn(min = 52.dp).padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(file in picked, { toggle() })
                        Text(file.title, Modifier.padding(start = 4.dp), style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}
