package io.github.vmg265.pspms.ui

import android.graphics.Bitmap
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AssistChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.AppModel
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.Found
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Results
import io.github.vmg265.pspms.media.formatTime
import io.github.vmg265.pspms.media.friendlyError
import io.github.vmg265.pspms.transfer.Item
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Search results outlive the page, so swiping away and back does not lose them. */
class FindState {
    var text by mutableStateOf("")
    var results by mutableStateOf<Results?>(null)
    var error by mutableStateOf<String?>(null)
    var busy by mutableStateOf(false)
    var limit = 20
    var job: Job? = null
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FindScreen(model: AppModel, state: FindState, onAddFiles: () -> Unit) {
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    val settings by model.settings.collectAsStateWithLifecycle()
    val shared by model.sharedLink.collectAsStateWithLifecycle()

    fun search(query: String = state.text, limit: Int = 20) {
        if (query.isBlank()) return
        focus.clearFocus()
        state.text = query
        state.limit = limit
        state.job?.cancel()
        state.busy = true
        state.error = null
        if (limit == 20) state.results = null
        model.change { it.copy(searches = (listOf(query.trim()) + it.searches.filterNot { old -> old.equals(query.trim(), true) }).take(8)) }
        state.job = model.scope.launch {
            try {
                state.results = withContext(Dispatchers.IO) { model.youTube.search(query, limit) }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                state.error = friendlyError(e)
                model.note("Search failed: ${friendlyError(e)}")
            }
            state.busy = false
        }
    }

    LaunchedEffect(shared) {
        shared?.let { model.sharedLink.value = null; search(it) }
    }

    Column(Modifier.fillMaxSize()) {
        PageTitle("Find") { QuietButton("Add files", R.drawable.ic_plus, Modifier.padding(end = 12.dp), onClick = onAddFiles) }
        OutlinedTextField(
            state.text, { state.text = it }, Modifier.fillMaxWidth().padding(horizontal = Edge), singleLine = true, shape = RoundedCornerShape(14.dp),
            placeholder = { Text("Song, video or YouTube link") }, leadingIcon = { Glyph(R.drawable.ic_search) },
            trailingIcon = { if (state.text.isNotEmpty()) GlyphButton(R.drawable.ic_x, "Clear") { state.text = ""; state.results = null; state.error = null } },
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search), keyboardActions = KeyboardActions(onSearch = { search() }),
            colors = OutlinedTextFieldDefaults.colors(focusedContainerColor = wave.surface, unfocusedContainerColor = wave.surface),
        )
        if (state.busy) LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = Edge, vertical = 10.dp).height(4.dp), trackColor = wave.raised) else Spacer(Modifier.height(14.dp))
        val results = state.results
        when {
            state.error != null -> Empty(R.drawable.ic_circle_alert, "The search did not work", state.error!!) { QuietButton("Try again", R.drawable.ic_rotate_ccw) { search() } }
            results != null && results.entries.isEmpty() -> Empty(R.drawable.ic_search, "Nothing found", "Try fewer words, or paste the link instead.")
            results != null -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = Edge, end = 8.dp, bottom = 24.dp)) {
                results.playlist?.let { item { ResultRow(model, it) } }
                items(results.entries, key = { it.url }) { ResultRow(model, it) }
                if (results.more && state.limit < 100) item {
                    Row(Modifier.fillMaxWidth().padding(16.dp), Arrangement.Center) { QuietButton("Show more", R.drawable.ic_chevron_down, enabled = !state.busy) { search(limit = state.limit + 20) } }
                }
            }
            state.busy -> {}
            else -> Column(Modifier.verticalScroll(rememberScrollState()).padding(horizontal = Edge), Arrangement.spacedBy(14.dp)) {
                if (settings.searches.isNotEmpty()) Column {
                    Note("Recent searches")
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        settings.searches.take(6).forEach { query ->
                            AssistChip({ search(query) }, { Text(query, maxLines = 1, overflow = TextOverflow.Ellipsis) }, leadingIcon = { Glyph(R.drawable.ic_clock, size = 16.dp) })
                        }
                    }
                }
                Panel("Good to know") {
                    Note("In the YouTube app, tap Share and pick PSP Media Suite to open a video or a whole playlist here.")
                    Note("Already have the files? Use Add files, or share them to this app.")
                    Note("You can fill the queue without a PSP and sync later.")
                }
            }
        }
    }
}

@Composable
private fun ResultRow(model: AppModel, found: Found) {
    val queue by model.engine.items.collectAsStateWithLifecycle()
    val shelves by model.shelves.collectAsStateWithLifecycle()
    val picture by produceState<Bitmap?>(null, found.thumbnail) { if (found.thumbnail.isNotEmpty()) value = withContext(Dispatchers.IO) { model.youTube.picture(found.thumbnail) } }
    Row(Modifier.fillMaxWidth().padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
        Picture(picture, if (found.isPlaylist) R.drawable.ic_list_music else R.drawable.ic_music, Modifier.size(92.dp, 52.dp))
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text(found.title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            val length = if (found.isPlaylist) (if (found.count > 0) "${found.count} items" else "Playlist") else formatTime(found.seconds)
            Text(listOf(found.artist, length).filter { it.isNotEmpty() }.joinToString("  •  "), color = wave.muted, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        for (kind in listOf(Kind.AUDIO, Kind.VIDEO)) {
            val queued = queue.any { it.source == found.url && it.kind == kind && !it.finished }
            val there = remember(shelves, found) { !found.isPlaylist && model.isOnPsp(found.title, kind) }
            val name = if (kind == Kind.AUDIO) "music" else "video"
            GlyphButton(
                if (queued || there) R.drawable.ic_circle_check else kind.icon,
                if (there) "Already on your PSP as $name" else if (queued) "In the queue as $name" else "Save as $name", enabled = !queued,
                tint = if (there) wave.good else Color.White,
            ) { model.queue(listOf(Item.of(found, kind))) }
        }
    }
    HorizontalDivider(color = wave.line.copy(alpha = .6f))
}
