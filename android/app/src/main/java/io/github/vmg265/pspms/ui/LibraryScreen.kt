package io.github.vmg265.pspms.ui

import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.AppModel
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.MediaFile
import io.github.vmg265.pspms.media.formatSize
import io.github.vmg265.pspms.media.formatTime

private enum class Sort(val label: String) { NAME("Name"), NEWEST("Newest first"), LARGEST("Largest first") }

@OptIn(ExperimentalFoundationApi::class, ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(model: AppModel, kind: Kind, onConnect: () -> Unit) {
    val shelves by model.shelves.collectAsStateWithLifecycle()
    val psp by model.psp.collectAsStateWithLifecycle()
    val shelf = shelves.getValue(kind)
    var sort by rememberSaveable { mutableStateOf(Sort.NAME) }
    var finding by rememberSaveable { mutableStateOf(false) }
    var words by rememberSaveable { mutableStateOf("") }
    var chosen by remember { mutableStateOf(setOf<String>()) }
    var opened by remember { mutableStateOf<MediaFile?>(null) }
    var deleting by remember { mutableStateOf<List<MediaFile>>(emptyList()) }
    var adding by remember { mutableStateOf<List<MediaFile>>(emptyList()) }

    val files = remember(shelf.files, sort, words) {
        val wanted = words.lowercase().split(' ').filter { it.isNotEmpty() }
        shelf.files.filter { file -> wanted.all { it in file.path.lowercase() } }.let { list ->
            when (sort) { Sort.NAME -> list; Sort.NEWEST -> list.sortedByDescending { it.modified }; Sort.LARGEST -> list.sortedByDescending { it.size } }
        }
    }
    LaunchedEffect(shelf.files) { chosen = chosen.intersect(shelf.files.map { it.path }.toSet()) }
    BackHandler(chosen.isNotEmpty()) { chosen = emptySet() }
    BackHandler(finding && chosen.isEmpty()) { finding = false; words = "" }
    val selection = files.filter { it.path in chosen }

    Column(Modifier.fillMaxSize()) {
        if (chosen.isNotEmpty()) PageTitle("${selection.size}", "selected\n${formatSize(selection.sumOf { it.size })}") {
            if (kind.hasPlaylists) GlyphButton(R.drawable.ic_list_plus, "Add to playlist") { adding = selection }
            GlyphButton(R.drawable.ic_trash_2, "Delete") { deleting = selection }
            GlyphButton(R.drawable.ic_x, "Clear selection") { chosen = emptySet() }
        } else PageTitle(kind.count(2).substringAfter(' ').let { if (kind == Kind.AUDIO) "Music" else it.replaceFirstChar(Char::uppercase) },
            if (shelf.files.isEmpty()) "" else "${kind.count(shelf.files.size)}\n${formatSize(shelf.files.sumOf { it.size })}") {
            if (shelf.files.isNotEmpty()) {
                GlyphButton(R.drawable.ic_search, "Search") { finding = !finding; words = "" }
                Box {
                    var open by remember { mutableStateOf(false) }
                    GlyphButton(R.drawable.ic_ellipsis, "Sort and refresh") { open = true }
                    DropdownMenu(open, { open = false }) {
                        Sort.entries.forEach { option ->
                            DropdownMenuItem({ Text(option.label) }, { sort = option; open = false }, trailingIcon = { if (sort == option) Glyph(R.drawable.ic_check, size = 18.dp, tint = Key) })
                        }
                        DropdownMenuItem({ Text("Refresh") }, { open = false; model.refresh(kind) })
                    }
                }
            }
        }
        if (finding) OutlinedTextField(words, { words = it }, Modifier.fillMaxWidth().padding(start = Edge, end = Edge, bottom = 12.dp), singleLine = true,
            shape = RoundedCornerShape(14.dp), placeholder = { Text("Search your ${kind.count(2).substringAfter(' ')}") })
        when {
            psp == null -> Empty(R.drawable.ic_usb, "Connect your PSP", "Use a USB OTG cable, the phone's SD card slot, or Wi-Fi.") { MainButton("Connect", onClick = onConnect) }
            files.isEmpty() && shelf.loading -> Empty(kind.icon, "Reading your PSP…", "")
            files.isEmpty() && words.isNotBlank() -> Empty(R.drawable.ic_search, "No matches", "Nothing here is called “${words.trim()}”.")
            files.isEmpty() -> Empty(kind.icon, "No ${kind.count(2).substringAfter(' ')} yet", "Add some to the queue, then tap Sync.")
            else -> LazyVerticalGrid(
                GridCells.Adaptive(if (kind == Kind.AUDIO) 104.dp else 150.dp), Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = Edge, end = Edge, top = 6.dp, bottom = 24.dp),
                horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                items(files, key = { it.path }) { file ->
                    val picked = file.path in chosen
                    fun toggle() { chosen = if (picked) chosen - file.path else chosen + file.path }
                    Tile(model, file, picked, Modifier.combinedClickable(onLongClickLabel = "Select", onLongClick = ::toggle) { if (chosen.isEmpty()) opened = file else toggle() })
                }
            }
        }
    }

    opened?.let { FileSheet(model, it, { opened = null }, { adding = listOf(it) }, { deleting = listOf(it) }) }
    if (deleting.isNotEmpty()) {
        val list = deleting
        val one = list.size == 1
        Confirm(
            if (one) "Delete “${list[0].title}”?" else "Delete ${kind.count(list.size)}?",
            "This removes ${if (one) "it" else "them"} from the PSP${if (kind.hasPlaylists) " and from any playlists" else ""}. It cannot be undone.", "Delete", { deleting = emptyList() },
        ) { chosen = emptySet(); model.edit(kind, "Deleted ${kind.count(list.size)}") { it.delete(list) } }
    }
    if (adding.isNotEmpty()) PlaylistPicker(model, kind, adding) { adding = emptyList(); chosen = emptySet() }
}

@Composable
private fun details(model: AppModel, file: MediaFile) = produceState(model.knownDetails(file), file) { value = model.details(file) }

@Composable
private fun Tile(model: AppModel, file: MediaFile, picked: Boolean, modifier: Modifier) {
    val details by details(model, file)
    Column(modifier.semantics { selected = picked }) {
        Box(if (picked) Modifier.border(3.dp, Key, RoundedCornerShape(8.dp)).padding(5.dp) else Modifier) {
            Picture(details?.cover, file.kind.icon, Modifier.fillMaxWidth().aspectRatio(if (file.kind == Kind.AUDIO) 1f else 4 / 3f))
        }
        Text(file.title, Modifier.padding(top = 7.dp), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(details?.artist?.ifEmpty { null } ?: formatSize(file.size), color = wave.muted, style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FileSheet(model: AppModel, file: MediaFile, onClose: () -> Unit, onAdd: () -> Unit, onDelete: () -> Unit) {
    val details by details(model, file)
    var renaming by remember { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? -> uri?.let { model.setCover(file, it) }; onClose() }
    ModalBottomSheet(onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = wave.middle) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 12.dp)) {
            Row(Modifier.padding(horizontal = Edge), verticalAlignment = Alignment.CenterVertically) {
                Picture(details?.cover, file.kind.icon, Modifier.size(if (file.kind == Kind.AUDIO) 96.dp else 128.dp, 96.dp))
                Column(Modifier.padding(start = 16.dp)) {
                    Text(file.title, style = MaterialTheme.typography.headlineSmall, maxLines = 3, overflow = TextOverflow.Ellipsis)
                    details?.artist?.takeIf { it.isNotEmpty() }?.let { Text(it, color = wave.muted, style = MaterialTheme.typography.bodyLarge) }
                    Text(listOf(formatTime(details?.seconds), formatSize(file.size), file.folder).filter { it.isNotEmpty() }.joinToString("  •  "), color = wave.muted, style = MaterialTheme.typography.bodySmall)
                }
            }
            Column(Modifier.padding(top = 14.dp)) {
                if (file.kind.hasPlaylists) SheetAction(R.drawable.ic_list_plus, "Add to playlist") { onAdd(); onClose() }
                if (file.kind == Kind.VIDEO || file.kind == Kind.AUDIO && file.name.endsWith(".mp3", true)) SheetAction(R.drawable.ic_image_plus, "Change cover") { picker.launch("image/*") }
                SheetAction(R.drawable.ic_pencil, "Rename") { renaming = true }
                SheetAction(R.drawable.ic_trash_2, "Delete", wave.bad) { onDelete(); onClose() }
            }
        }
    }
    if (renaming) AskText("Rename", "Rename", file.title, { renaming = false }) { name -> onClose(); model.edit(file.kind) { it.rename(file, name) } }
}

@Composable
fun SheetAction(icon: Int, text: String, tint: Color = Color.White, onClick: () -> Unit) = ListItem(
    { Text(text, color = tint, style = MaterialTheme.typography.bodyLarge) }, Modifier.combinedClickable(onClick = onClick).padding(horizontal = 4.dp),
    leadingContent = { Glyph(icon, size = 22.dp, tint = tint) }, colors = ListItemDefaults.colors(containerColor = Color.Transparent),
)

/** Lets the user pick a playlist, or make one, for the given files. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PlaylistPicker(model: AppModel, kind: Kind, files: List<MediaFile>, onClose: () -> Unit) {
    val names by produceState<List<String>?>(null) { value = model.readPlaylists { it.playlists.names(kind) }.orEmpty() }
    var naming by remember { mutableStateOf(false) }
    fun add(name: String, new: Boolean) = model.editPlaylists("Added ${kind.count(files.size)} to “$name”") { library ->
        library.playlists.add(kind, if (new) library.playlists.create(kind, name) else name, files.map { it.path })
    }
    ModalBottomSheet(onClose, containerColor = wave.middle) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 12.dp)) {
            Text("Add ${kind.count(files.size)} to", Modifier.padding(horizontal = Edge, vertical = 6.dp), style = MaterialTheme.typography.titleLarge)
            names?.forEach { name -> SheetAction(R.drawable.ic_list_music, name) { add(name, false); onClose() } }
            SheetAction(R.drawable.ic_plus, "New playlist", Key) { naming = true }
        }
    }
    if (naming) AskText("New playlist", "Create", onDismiss = { naming = false }) { add(it, true); onClose() }
}
