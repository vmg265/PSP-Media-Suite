package io.github.vmg265.pspms.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.vmg265.pspms.AppModel
import io.github.vmg265.pspms.R
import io.github.vmg265.pspms.media.formatSize
import io.github.vmg265.pspms.storage.Connection
import io.github.vmg265.pspms.storage.FtpAddress
import io.github.vmg265.pspms.storage.FtpStorage
import io.github.vmg265.pspms.storage.Volume
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val PICK_HINT =
    if (Build.VERSION.SDK_INT >= 29) "Android asks once. Tap Use this folder at the bottom." else "Android asks once. Pick the drive in the menu on the left, then tap Select."

val Connection.icon get() = when (this) {
    Connection.USB -> R.drawable.ic_usb
    Connection.SD_CARD -> R.drawable.ic_memory_stick
    Connection.FTP -> R.drawable.ic_wifi
    Connection.FOLDER -> R.drawable.ic_folder
    Connection.DEMO -> R.drawable.ic_flask_conical
}

/** Every way to reach a PSP, with what is plugged in right now at the top. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConnectSheet(model: AppModel, onClose: () -> Unit) {
    val psp by model.psp.collectAsStateWithLifecycle()
    val connecting by model.connecting.collectAsStateWithLifecycle()
    val ports by model.portChanges.collectAsStateWithLifecycle()
    val settings by model.settings.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var resumed by remember { mutableIntStateOf(0) }
    LifecycleResumeEffect(Unit) { resumed++; onPauseOrDispose {} } // the user may be back from giving permission
    val volumes = remember(ports, resumed) { model.finder.volumes() }
    val usbPlugged = remember(ports, resumed) { model.finder.hasUsbStorage() }
    val sdAllowed = remember(resumed) { model.finder.canUseSdCards() }

    var opening by remember { mutableStateOf<Volume?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        result.data?.data?.let { tree ->
            val volume = opening
            model.connectFolder(tree, if (volume == null) Connection.FOLDER else if (volume.isUsb) Connection.USB else Connection.SD_CARD, volume?.name)
        }
    }
    fun pick(volume: Volume?) {
        opening = volume
        val access = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
        picker.launch((volume?.picker ?: Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)).addFlags(access))
    }

    // Close once something new is connected, but not because of what was connected before.
    val before = remember { model.psp.value?.storage }
    LaunchedEffect(psp) { if (psp != null && psp?.storage !== before) onClose() }

    ModalBottomSheet(onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = wave.middle) {
        Column(Modifier.verticalScroll(rememberScrollState()).imePadding().navigationBarsPadding().padding(horizontal = Edge).padding(bottom = 16.dp), Arrangement.spacedBy(12.dp)) {
            Text("Connect your PSP", style = MaterialTheme.typography.displayMedium)
            connecting?.let {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) { CircularProgressIndicator(Modifier.padding(4.dp)); Text(it) }
            }
            psp?.let { current ->
                Panel(current.storage.name) {
                    Note(current.space?.let { "${formatSize(it.free)} free of ${formatSize(it.total)}" } ?: "Connected")
                    QuietButton("Disconnect", R.drawable.ic_log_out) { model.disconnect(forget = true) }
                    if (current.storage.connection in setOf(Connection.USB, Connection.SD_CARD)) Note("Before pulling the cable or card, also tap Eject in Android's notification.")
                }
            }

            Panel("USB cable (OTG)") {
                val drives = volumes.filter { it.isUsb }
                if (drives.isEmpty() && !usbPlugged) Note("Plug the PSP into the phone with an OTG adapter. On the PSP, choose Settings → USB Connection.")
                drives.forEach { drive ->
                    MainButton("Open ${drive.name}", R.drawable.ic_usb, enabled = connecting == null) { drive.folder?.let { model.connectCard(it, drive.name, isUsb = true) } ?: pick(drive) }
                    if (drive.folder == null) Note(PICK_HINT)
                }
                if (usbPlugged && drives.isEmpty()) Note("Something is plugged in, but Android has not opened it. The app can talk to the PSP directly instead.")
                if (usbPlugged) (if (drives.isEmpty()) MainButton("Connect directly", R.drawable.ic_usb, enabled = connecting == null) { model.connectUsb() } else QuietButton("Connect directly instead", enabled = connecting == null) { model.connectUsb() })
            }

            Panel("SD card in this phone") {
                val cards = volumes.filter { !it.isUsb }
                if (cards.isEmpty()) Note("Put the PSP's memory card in the phone's card slot. A Memory Stick needs a microSD to Pro Duo adapter, with the microSD card moved to the phone.")
                cards.forEach { card ->
                    when {
                        card.folder != null -> MainButton("Open ${card.name}", R.drawable.ic_memory_stick, enabled = connecting == null) { model.connectCard(card.folder, card.name, isUsb = false) }
                        Build.VERSION.SDK_INT >= 30 && !sdAllowed -> {
                            Note("Android only opens a whole SD card to apps with “All files access”.")
                            MainButton("Allow access", R.drawable.ic_memory_stick) {
                                val own = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:${context.packageName}"))
                                runCatching { context.startActivity(own) }.onFailure { context.startActivity(Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)) }
                            }
                        }
                        else -> {
                            MainButton("Open ${card.name}", R.drawable.ic_memory_stick, enabled = connecting == null) { pick(card) }
                            Note(PICK_HINT)
                        }
                    }
                }
            }

            Panel("Wi-Fi (FTP)") {
                var host by remember { mutableStateOf(settings.ftpHost) }
                var user by remember { mutableStateOf(settings.ftpUser) }
                var password by remember { mutableStateOf(settings.ftpPassword) }
                var login by remember { mutableStateOf(user.isNotEmpty()) }
                var scanning by remember { mutableStateOf(false) }
                var found by remember { mutableStateOf<List<FtpAddress>?>(null) }
                fun connect(address: FtpAddress?) { if (address == null) model.say("Enter an address such as 192.168.1.20") else model.connectFtp(address) }
                Note("Start an FTP server on the PSP (custom firmware needed), with the PSP and phone on the same Wi-Fi. The PSP shows its address.")
                OutlinedTextField(host, { host = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("PSP address") }, placeholder = { Text("192.168.1.20") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go), keyboardActions = KeyboardActions(onGo = { connect(FtpAddress.parse(host, user, password)) }))
                if (login) {
                    OutlinedTextField(user, { user = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("User name") })
                    OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("Password") }, visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
                } else TextButton({ login = true }) { Text("It needs a user name and password") }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    MainButton("Connect", R.drawable.ic_wifi, enabled = host.isNotBlank() && connecting == null) { connect(FtpAddress.parse(host, user, password)) }
                    QuietButton(if (scanning) "Searching…" else "Find it", R.drawable.ic_search, enabled = !scanning) {
                        scanning = true
                        scope.launch {
                            val own = model.finder.wifiAddress()
                            if (own == null) model.say("Connect the phone to Wi-Fi first") else found = withContext(Dispatchers.IO) { FtpStorage.scan(own) }
                            scanning = false
                        }
                    }
                }
                found?.let { list ->
                    if (list.isEmpty()) Note("No FTP server found. Check that it is running on the PSP.")
                    list.forEach { address -> QuietButton("Connect to $address", R.drawable.ic_wifi) { host = address.toString(); connect(address.copy(user = user, password = password)) } }
                }
            }
            QuietButton("Choose any folder", R.drawable.ic_folder) { pick(null) }
        }
    }
}
