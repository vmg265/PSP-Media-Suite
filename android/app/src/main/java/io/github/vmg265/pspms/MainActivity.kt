package io.github.vmg265.pspms

import android.Manifest
import android.content.Intent
import android.graphics.Color as SystemColor
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.YouTube
import io.github.vmg265.pspms.ui.BackupScreen
import io.github.vmg265.pspms.ui.ConnectSheet
import io.github.vmg265.pspms.ui.DeveloperScreen
import io.github.vmg265.pspms.ui.Dock
import io.github.vmg265.pspms.ui.Edge
import io.github.vmg265.pspms.ui.FindScreen
import io.github.vmg265.pspms.ui.FindState
import io.github.vmg265.pspms.ui.Glyph
import io.github.vmg265.pspms.ui.Key
import io.github.vmg265.pspms.ui.LibraryScreen
import io.github.vmg265.pspms.ui.PlaylistsScreen
import io.github.vmg265.pspms.ui.QueueSheet
import io.github.vmg265.pspms.ui.SettingsScreen
import io.github.vmg265.pspms.ui.WaveBackground
import io.github.vmg265.pspms.ui.WaveTheme
import io.github.vmg265.pspms.ui.isShort
import kotlinx.coroutines.launch

enum class Page(val label: String, val icon: Int) {
    FIND("Find", R.drawable.ic_search), MUSIC("Music", R.drawable.ic_music), VIDEOS("Videos", R.drawable.ic_film), PHOTOS("Photos", R.drawable.ic_image),
    PLAYLISTS("Playlists", R.drawable.ic_list_music), BACKUP("Backup", R.drawable.ic_archive), SETTINGS("Settings", R.drawable.ic_settings),
    DEVELOPER("Developer", R.drawable.ic_flask_conical),
}

class MainActivity : ComponentActivity() {
    private val model get() = (application as App).model

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(SystemColor.TRANSPARENT), SystemBarStyle.dark(SystemColor.TRANSPARENT))
        if (savedInstanceState == null) receive(intent)
        setContent { AppScreen(model) }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receive(intent)
    }

    /** Takes in what other apps share: links go to the search page, files into the queue. */
    @Suppress("DEPRECATION")
    private fun receive(intent: Intent) {
        val files = when (intent.action) {
            Intent.ACTION_SEND -> listOfNotNull(intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
            Intent.ACTION_SEND_MULTIPLE -> intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty()
            else -> return
        }
        val text = intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty()
        if (files.isNotEmpty()) model.queueFiles(files) else if (text.isNotBlank()) model.sharedLink.value = if (YouTube.isLink(text)) YouTube.link(text) else text
    }
}

@Composable
fun AppScreen(model: AppModel) {
    val settings by model.settings.collectAsStateWithLifecycle()
    val shared by model.sharedLink.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    val pages = Page.entries.filter { it != Page.DEVELOPER || settings.developer }
    val pager = rememberPagerState(initialPage = 0) { pages.size }
    val find = remember { FindState() }
    val snackbar = remember { SnackbarHostState() }
    var connecting by rememberSaveable { mutableStateOf(false) }
    var queueOpen by rememberSaveable { mutableStateOf(false) }
    var openDeveloper by remember { mutableStateOf(false) }
    LaunchedEffect(openDeveloper, settings.developer) { // only once the page has been added
        if (openDeveloper && settings.developer) { openDeveloper = false; pager.scrollToPage(Page.DEVELOPER.ordinal) }
    }

    val files = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { if (it.isNotEmpty()) model.queueFiles(it) }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    val running by model.engine.running.collectAsStateWithLifecycle()
    LaunchedEffect(running) { if (running && Build.VERSION.SDK_INT >= 33) notifications.launch(Manifest.permission.POST_NOTIFICATIONS) }
    LaunchedEffect(Unit) {
        model.messages.collect { message -> launch { snackbar.currentSnackbarData?.dismiss(); snackbar.showSnackbar(message) } }
    }
    LaunchedEffect(shared) { if (shared != null) pager.scrollToPage(0) }

    WaveTheme(settings.waveColour) {
        CompositionLocalProvider(LocalContentColor provides Color.White) {
            Box(Modifier.fillMaxSize()) {
                WaveBackground()
                Column(Modifier.fillMaxSize().statusBarsPadding()) {
                    Crossbar(
                        pages, pager.currentPage, Modifier.windowInsetsPadding(WindowInsets.displayCutout.only(WindowInsetsSides.Horizontal)),
                        onUnlock = {
                            if (!settings.developer) { model.change { it.copy(developer = true) }; model.say("Developer mode is on") }
                            openDeveloper = true
                        },
                        onCount = { if (!settings.developer) model.say("$it more ${if (it == 1) "tap" else "taps"} to turn on developer mode") },
                    ) { scope.launch { pager.animateScrollToPage(it) } }
                    Box(Modifier.weight(1f).imePadding()) {
                        HorizontalPager(pager, Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.displayCutout.only(WindowInsetsSides.Horizontal)), key = { pages[it] }) { n ->
                            when (pages[n]) {
                                Page.FIND -> FindScreen(model, find) { files.launch(arrayOf("audio/*", "video/*", "image/*", "application/ogg")) }
                                Page.MUSIC -> LibraryScreen(model, Kind.AUDIO) { connecting = true }
                                Page.VIDEOS -> LibraryScreen(model, Kind.VIDEO) { connecting = true }
                                Page.PHOTOS -> LibraryScreen(model, Kind.PHOTO) { connecting = true }
                                Page.PLAYLISTS -> PlaylistsScreen(model) { connecting = true }
                                Page.BACKUP -> BackupScreen(model)
                                Page.SETTINGS -> SettingsScreen(model)
                                Page.DEVELOPER -> DeveloperScreen(model)
                            }
                        }
                        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter))
                    }
                    Dock(model, { connecting = true }, { queueOpen = true })
                }
            }
            if (connecting) ConnectSheet(model) { connecting = false }
            if (queueOpen) QueueSheet(model) { queueOpen = false }
        }
    }
}

/** The row of icons along the top, after the PSP's own menu. The chosen one grows. */
@Composable
private fun Crossbar(pages: List<Page>, selected: Int, modifier: Modifier, onUnlock: () -> Unit, onCount: (Int) -> Unit, onPick: (Int) -> Unit) {
    val scroll = rememberScrollState()
    val cell = 78.dp
    val logo = 48.dp + Edge
    val density = LocalDensity.current
    val short = isShort()
    var taps by remember { mutableStateOf(0 to 0L) }
    LaunchedEffect(selected, scroll.maxValue) {
        // Keeps the chosen icon second from the left, with the one before it still in reach.
        with(density) { scroll.animateScrollTo(if (selected == 0) 0 else (logo + cell * (selected - 1)).roundToPx()) }
    }
    Row(modifier.horizontalScroll(scroll).padding(start = Edge, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Image(
            painterResource(R.drawable.logo), "PSP Media Suite",
            Modifier.size(44.dp).clip(RoundedCornerShape(6.dp)).clickable(remember { MutableInteractionSource() }, null) {
                val now = System.currentTimeMillis()
                val count = if (now - taps.second < 3000) taps.first + 1 else 1
                taps = count to now
                if (count == 7) { taps = 0 to 0L; onUnlock() } else if (count >= 4) onCount(7 - count)
            },
        )
        Spacer(Modifier.width(4.dp))
        pages.forEachIndexed { n, page ->
            val on = n == selected
            val size by animateDpAsState(if (on) (if (short) 28.dp else 40.dp) else if (short) 22.dp else 27.dp, label = "size")
            val bar by animateDpAsState(if (on) 30.dp else 0.dp, label = "bar")
            val strength by animateFloatAsState(if (on) 1f else .8f, label = "strength")
            Column(
                Modifier.width(cell).height(if (short) 64.dp else 94.dp).clip(RoundedCornerShape(12.dp)).selectable(on, role = Role.Tab) { onPick(n) }.alpha(strength),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Box(Modifier.height(if (short) 32.dp else 56.dp), Alignment.Center) { Glyph(page.icon, size = size) }
                Text(page.label, style = if (on) MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.Bold) else MaterialTheme.typography.bodySmall, maxLines = 1)
                Box(Modifier.padding(top = if (short) 3.dp else 5.dp).size(bar, 4.dp).background(Key, RoundedCornerShape(2.dp)))
            }
        }
    }
}
