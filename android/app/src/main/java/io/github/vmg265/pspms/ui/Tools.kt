package io.github.vmg265.pspms.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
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
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.AppModel
import io.github.vmg265.pspms.BackupState
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.VideoFit
import io.github.vmg265.pspms.media.VideoQuality
import io.github.vmg265.pspms.media.formatSize
import io.github.vmg265.pspms.storage.Connection
import io.github.vmg265.pspms.transfer.Existing
import io.github.vmg265.pspms.transfer.Section

@Composable
private fun ScrollingPage(title: String, content: @Composable ColumnScope.() -> Unit) = Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
    PageTitle(title)
    Column(Modifier.widthIn(max = 680.dp).padding(horizontal = Edge).padding(bottom = 28.dp), Arrangement.spacedBy(14.dp), content = content)
}

@Composable
private fun Toggle(text: String, on: Boolean, onChange: (Boolean) -> Unit) = Row(
    Modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = onChange).heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically,
) {
    Text(text, Modifier.weight(1f).padding(end = 12.dp), style = MaterialTheme.typography.bodyLarge)
    Switch(on, null)
}

@Composable
fun BackupScreen(model: AppModel) {
    val settings by model.settings.collectAsStateWithLifecycle()
    val psp by model.psp.collectAsStateWithLifecycle()
    val state by model.backup.collectAsStateWithLifecycle()
    val syncing by model.engine.running.collectAsStateWithLifecycle()
    var sections by remember { mutableStateOf(Section.entries.toSet()) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { it?.let(model::chooseBackupFolder) }
    val busy = state is BackupState.Comparing || state is BackupState.Copying

    ScrollingPage("Backup") {
        Note("Keep a copy of your PSP on this phone, or move your library to another PSP. Files that are already there are skipped, and nothing is ever deleted.")
        Panel("Folder on this phone") {
            val name = remember(settings.backupFolder) {
                settings.backupFolder.takeIf { it.isNotEmpty() }?.let { runCatching { DocumentsContract.getTreeDocumentId(Uri.parse(it)).substringAfter(':') }.getOrNull() }
            }
            Note(name ?: "No folder chosen yet")
            QuietButton("Choose folder", R.drawable.ic_folder, enabled = !busy) { picker.launch(null) }
        }
        Panel("What to include") {
            Column {
                Section.entries.forEach { section ->
                    val on = section in sections
                    Row(Modifier.fillMaxWidth().toggleable(on, enabled = !busy, role = Role.Checkbox) { sections = if (it) sections + section else sections - section }.heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(on, null)
                        Text(section.label, Modifier.padding(start = 12.dp), style = MaterialTheme.typography.bodyLarge)
                    }
                }
            }
        }
        val ready = psp != null && settings.backupFolder.isNotEmpty() && sections.isNotEmpty() && !busy && !syncing
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            MainButton("Back up", R.drawable.ic_arrow_down, enabled = ready) { model.compare(true, sections) }
            QuietButton("Restore to PSP", R.drawable.ic_arrow_up, enabled = ready) { model.compare(false, sections) }
        }
        if (psp == null) Note("Connect your PSP first.")
        when (val now = state) {
            is BackupState.Comparing -> Panel { Text("Comparing files…"); LinearProgressIndicator(Modifier.fillMaxWidth(), trackColor = wave.raised) }
            is BackupState.Copying -> Panel {
                Text("${(now.progress * 100).toInt()}%  ${now.name}", style = MaterialTheme.typography.titleSmall, maxLines = 1)
                LinearProgressIndicator({ now.progress }, Modifier.fillMaxWidth(), trackColor = wave.raised)
                QuietButton("Stop", R.drawable.ic_square, onClick = model::stopBackup)
            }
            is BackupState.Finished -> Panel { Text(now.message, style = MaterialTheme.typography.titleSmall) }
            else -> {}
        }
    }
    (state as? BackupState.Ready)?.let { ready ->
        val plan = ready.plan
        val details = listOfNotNull("${plan.present} are already there.".takeIf { plan.present > 0 }, "${plan.changed} replace a different copy.".takeIf { plan.changed > 0 }).joinToString(" ")
        Confirm("Copy ${plan.copies.size} files (${formatSize(plan.size)}) to ${if (ready.toPhone) "this phone" else "your PSP"}?", details.ifEmpty { "Nothing is deleted on either side." }, "Copy", {
            if (model.backup.value === ready) model.forgetBackup()
        }) { model.runBackup(ready) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(model: AppModel) {
    val settings by model.settings.collectAsStateWithLifecycle()
    val log by model.log.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var showLog by remember { mutableStateOf(false) }
    fun open(url: String) { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } }

    ScrollingPage("Settings") {
        Panel("Wave colour") {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                WaveColour.entries.forEach { colour ->
                    val on = settings.waveColour.equals(colour.name, true)
                    Box(
                        Modifier.size(48.dp).clip(CircleShape).selectable(on, role = Role.RadioButton) { model.change { it.copy(waveColour = colour.name) } }
                            .semantics { contentDescription = colour.label }.border(2.dp, if (on) Color.White else Color.Transparent, CircleShape).padding(8.dp)
                            .clip(CircleShape).background(lerp(WavePalette(colour).bright, Color.White, .22f)),
                    )
                }
            }
            Toggle("Change with the month, like the PSP", settings.waveColour == "month") { on -> model.change { it.copy(waveColour = if (on) "month" else WaveColour.of("month").name) } }
        }
        Panel("Copying to the PSP") {
            Column {
                Choice("Video quality", VideoQuality.entries.map { it to "${it.label} (${it.video} kbps)" }, settings.quality) { v -> model.change { it.copy(quality = v) } }
                Choice("Videos that are not widescreen", VideoFit.entries.map { it to it.label }, settings.fit) { v -> model.change { it.copy(fit = v) } }
                Choice("Music quality", listOf(128, 192, 256, 320).map { it to "$it kbps" }, settings.bitrate) { v -> model.change { it.copy(bitrate = v) } }
                Choice("When a file is already there", Existing.entries.map { it to it.label }, settings.existing) { v -> model.change { it.copy(existing = v) } }
                Choice("Items to prepare at once", (1..4).map { it to "$it" }, settings.jobs) { v -> model.change { it.copy(jobs = v) } }
            }
            Note("MP3s and videos the PSP can already play are copied as they are.")
        }
        Panel("Help") {
            Note("PSP Media Suite ${context.packageManager.getPackageInfo(context.packageName, 0).versionName}")
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                QuietButton("Activity log", R.drawable.ic_info) { showLog = true }
                QuietButton("Support group", R.drawable.ic_external_link) { open("https://t.me/psp_mediasuite") }
                QuietButton("GitHub", R.drawable.ic_external_link) { open("https://github.com/vmg265/PSP-Media-Suite") }
            }
        }
    }
    if (showLog) AlertDialog({ showLog = false }, { TextButton({ showLog = false }) { Text("Close") } }, title = { Text("Activity log", style = MaterialTheme.typography.titleLarge) },
        text = { SelectionContainer { Text(log.asReversed().joinToString("\n").ifEmpty { "Nothing has happened yet." }, Modifier.verticalScroll(rememberScrollState()), style = MaterialTheme.typography.bodySmall) } })
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DeveloperScreen(model: AppModel) {
    val psp by model.psp.collectAsStateWithLifecycle()
    val connecting by model.connecting.collectAsStateWithLifecycle()
    val on = psp?.storage?.connection == Connection.DEMO
    var full by remember { mutableStateOf(model.demo.nearlyFull) }
    ScrollingPage("Developer") {
        Panel("Demo PSP") {
            Note("A pretend PSP with sample music, videos, photos and playlists. It is a real folder on this phone, so syncing, renaming and everything else really happen.")
            Text(connecting ?: if (on) "Plugged in" else "Not plugged in", style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                MainButton("Plug in", R.drawable.ic_usb, enabled = !on && connecting == null) { model.connectDemo() }
                QuietButton("Pull the cable", R.drawable.ic_unplug, enabled = on) { model.demo.pullCable() }
                QuietButton("Queue sample files", R.drawable.ic_list_plus) { model.addSamples() }
            }
            Toggle("Pretend the memory card is nearly full", full) { full = it; model.demo.nearlyFull = it; if (on) model.refresh() }
        }
        Panel("This phone") {
            Note("Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT}), ${Build.SUPPORTED_ABIS.first()}\n${Build.MANUFACTURER} ${Build.MODEL}")
        }
        QuietButton("Turn off developer mode", R.drawable.ic_x) { model.change { it.copy(developer = false) }; if (on) model.disconnect() }
    }
}
