package io.github.vmg265.pspms

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.hardware.usb.UsbManager
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.util.LruCache
import androidx.core.content.ContextCompat
import io.github.vmg265.pspms.media.Converter
import io.github.vmg265.pspms.media.Ffmpeg
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Library
import io.github.vmg265.pspms.media.MediaFile
import io.github.vmg265.pspms.media.VideoFit
import io.github.vmg265.pspms.media.VideoQuality
import io.github.vmg265.pspms.media.YouTube
import io.github.vmg265.pspms.media.cleanFilename
import io.github.vmg265.pspms.media.friendlyError
import io.github.vmg265.pspms.storage.Connection
import io.github.vmg265.pspms.storage.DemoStorage
import io.github.vmg265.pspms.storage.FileStorage
import io.github.vmg265.pspms.storage.Finder
import io.github.vmg265.pspms.storage.FtpAddress
import io.github.vmg265.pspms.storage.FtpStorage
import io.github.vmg265.pspms.storage.PspStorage
import io.github.vmg265.pspms.storage.SafStorage
import io.github.vmg265.pspms.storage.Space
import io.github.vmg265.pspms.transfer.Backup
import io.github.vmg265.pspms.transfer.Engine
import io.github.vmg265.pspms.transfer.Existing
import io.github.vmg265.pspms.transfer.Item
import io.github.vmg265.pspms.transfer.Options
import io.github.vmg265.pspms.transfer.Section
import io.github.vmg265.pspms.transfer.Summary
import io.github.vmg265.pspms.transfer.TransferService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException

data class Settings(
    val waveColour: String = "month", val quality: VideoQuality = VideoQuality.STANDARD, val fit: VideoFit = VideoFit.FIT, val bitrate: Int = 192,
    val existing: Existing = Existing.SKIP, val jobs: Int = 2, val developer: Boolean = false,
    val ftpHost: String = "", val ftpUser: String = "", val ftpPassword: String = "", val backupFolder: String = "",
    val searches: List<String> = emptyList(),
)

data class Shelf(val files: List<MediaFile> = emptyList(), val loading: Boolean = false)

data class Psp(val storage: PspStorage, val space: Space?)

sealed interface BackupState {
    data object Idle : BackupState
    data object Comparing : BackupState
    data class Ready(val plan: Backup.Plan, val toPhone: Boolean) : BackupState
    data class Copying(val progress: Float, val name: String) : BackupState
    data class Finished(val message: String) : BackupState
}

/** Everything the screens show, and everything they can do. */
@OptIn(ExperimentalCoroutinesApi::class)
class AppModel(private val app: Context) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    // Memory Sticks get slower, not faster, when several things are read at once.
    private val reading = Dispatchers.IO.limitedParallelism(1)
    private val store = app.getSharedPreferences("settings", Context.MODE_PRIVATE)
    val finder = Finder(app)

    private val _settings = MutableStateFlow(load())
    val settings = _settings.asStateFlow()
    private val _psp = MutableStateFlow<Psp?>(null)
    val psp = _psp.asStateFlow()
    private val _connecting = MutableStateFlow<String?>(null)
    /** What the app is doing to connect, or null. */
    val connecting = _connecting.asStateFlow()
    private val _shelves = MutableStateFlow(Kind.entries.associateWith { Shelf() })
    val shelves = _shelves.asStateFlow()
    /** Counts up when playlists change, so screens read them again. */
    val playlistChanges = MutableStateFlow(0)
    /** Counts up when a card or cable comes or goes. */
    val portChanges = MutableStateFlow(0)
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val log = MutableStateFlow<List<String>>(emptyList())
    /** A link shared from another app, waiting for the Find page. */
    val sharedLink = MutableStateFlow<String?>(null)
    private val _backup = MutableStateFlow<BackupState>(BackupState.Idle)
    val backup = _backup.asStateFlow()

    val youTube = YouTube(app, ::note)
    private val ffmpeg by lazy { Ffmpeg.prepare(app) }
    val demo = DemoStorage(File(app.filesDir, "demo"))

    val engine = Engine(
        scope, File(app.cacheDir, "work"), File(app.filesDir, "queue.json"), { Converter(ffmpeg) }, youTube, ::copyFromPhone,
        { settings.value.run { Options(quality, fit, bitrate, existing, jobs) } }, ::note,
    )

    init {
        engine.onFinished = { summary -> scope.launch { finished(summary) } }
        val filter = IntentFilter(UsbManager.ACTION_USB_DEVICE_ATTACHED).apply { addAction(UsbManager.ACTION_USB_DEVICE_DETACHED) }
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context, intent: Intent) {
                scope.launch {
                    if (intent.action == UsbManager.ACTION_USB_DEVICE_DETACHED && psp.value?.storage?.id?.startsWith("usb:") == true) disconnect()
                    portChanges.update { it + 1 }
                    delay(2500) // Android needs a moment to mount what was plugged in
                    portChanges.update { it + 1 }
                }
            }
        }
        ContextCompat.registerReceiver(app, receiver, filter, ContextCompat.RECEIVER_EXPORTED)
        val cards = IntentFilter().apply {
            listOf(Intent.ACTION_MEDIA_MOUNTED, Intent.ACTION_MEDIA_UNMOUNTED, Intent.ACTION_MEDIA_REMOVED, Intent.ACTION_MEDIA_EJECT, Intent.ACTION_MEDIA_BAD_REMOVAL).forEach(::addAction)
            addDataScheme("file")
        }
        ContextCompat.registerReceiver(app, object : BroadcastReceiver() {
            override fun onReceive(context: Context, intent: Intent) { portChanges.update { it + 1 } }
        }, cards, ContextCompat.RECEIVER_EXPORTED)
        reconnect()
        scope.launch { watch() }
    }

    fun note(message: String) = log.update { (it + message).takeLast(500) }
    fun say(message: String) { messages.tryEmit(message) }

    private fun fail(error: Throwable) = say(friendlyError(error)).also { note(friendlyError(error)) }

    // ── Settings ──

    private fun load() = Settings(
        store.getString("wave", null) ?: "month",
        VideoQuality.entries.firstOrNull { it.name == store.getString("quality", null) } ?: VideoQuality.STANDARD,
        VideoFit.entries.firstOrNull { it.name == store.getString("fit", null) } ?: VideoFit.FIT,
        store.getInt("bitrate", 192), Existing.entries.firstOrNull { it.name == store.getString("existing", null) } ?: Existing.SKIP,
        store.getInt("jobs", 2), store.getBoolean("developer", false), store.getString("ftpHost", null) ?: "", store.getString("ftpUser", null) ?: "",
        store.getString("ftpPassword", null) ?: "", store.getString("backup", null) ?: "",
        store.getString("searches", null)?.split('\n')?.filter { it.isNotBlank() } ?: emptyList(),
    )

    fun change(edit: (Settings) -> Settings) {
        val s = edit(settings.value)
        _settings.value = s
        store.edit().putString("wave", s.waveColour).putString("quality", s.quality.name).putString("fit", s.fit.name).putInt("bitrate", s.bitrate)
            .putString("existing", s.existing.name).putInt("jobs", s.jobs).putBoolean("developer", s.developer).putString("ftpHost", s.ftpHost)
            .putString("ftpUser", s.ftpUser).putString("ftpPassword", s.ftpPassword).putString("backup", s.backupFolder)
            .putString("searches", s.searches.joinToString("\n")).apply()
    }

    // ── Connecting ──

    private fun connect(what: String, remember: String?, quiet: Boolean = false, open: suspend () -> PspStorage): Job = scope.launch {
        if (engine.running.value) {
            say("Wait for the sync to finish first")
            return@launch
        }
        _connecting.value = what
        try {
            val storage = withContext(Dispatchers.IO) { open().also { it.list("") } } // a first look, so problems show now
            psp.value?.storage?.takeIf { it !== storage }?.let { old -> withContext(Dispatchers.IO) { runCatching { old.close() } } }
            _psp.value = Psp(storage, withContext(Dispatchers.IO) { runCatching { storage.space() }.getOrNull() })
            note("Connected: ${storage.name}")
            remember?.let { store.edit().putString("last", it).apply() }
            covers.evictAll()
            refresh()
        } catch (e: Exception) {
            if (!quiet) fail(e)
        } finally {
            _connecting.value = null
        }
    }

    fun connectFolder(tree: Uri, connection: Connection, name: String? = null, quiet: Boolean = false) {
        runCatching { app.contentResolver.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) }
        val label = name ?: treeName(tree)
        connect("Opening $label…", "tree|${connection.name}|$label|$tree", quiet) { SafStorage(app, tree, label, connection) }
    }

    private fun treeName(tree: Uri): String {
        val id = runCatching { DocumentsContract.getTreeDocumentId(tree) }.getOrDefault("")
        return id.substringAfterLast('/').substringAfterLast(':').ifEmpty { "PSP" }
    }

    fun connectCard(folder: File, name: String, isUsb: Boolean, quiet: Boolean = false) {
        val connection = if (isUsb) Connection.USB else Connection.SD_CARD
        connect("Opening $name…", "file|${connection.name}|$name|${folder.path}", quiet) { FileStorage(folder, "file:${folder.path}", name, connection) }
    }

    fun connectUsb() { connect("Connecting over USB…", null) { finder.openUsb() } }

    fun connectFtp(address: FtpAddress, quiet: Boolean = false) {
        change { it.copy(ftpHost = address.toString(), ftpUser = address.user, ftpPassword = address.password) }
        connect("Looking for the PSP at $address…", "ftp", quiet) { FtpStorage(address).also { it.connect() } }
    }

    fun connectDemo() { connect("Getting the demo PSP ready…", null) { demo.also { it.plugIn(ffmpeg) } } }

    /** Goes back to what was connected last time, without a word when it is not there. */
    private fun reconnect() {
        val parts = (store.getString("last", null) ?: return).split("|", limit = 4)
        when (parts[0]) {
            "tree" -> connectFolder(Uri.parse(parts[3]), Connection.valueOf(parts[1]), parts[2], quiet = true)
            "file" -> if (finder.canUseSdCards()) connectCard(File(parts[3]), parts[2], parts[1] == Connection.USB.name, quiet = true)
            "ftp" -> settings.value.run { FtpAddress.parse(ftpHost, ftpUser, ftpPassword) }?.let { connectFtp(it, quiet = true) }
        }
    }

    fun disconnect(forget: Boolean = false) {
        val storage = psp.value?.storage ?: return
        _psp.value = null
        _shelves.value = Kind.entries.associateWith { Shelf() }
        if (forget) store.edit().remove("last").apply()
        note("Disconnected: ${storage.name}")
        scope.launch(Dispatchers.IO) { runCatching { storage.close() } }
        portChanges.update { it + 1 }
    }

    /** Notices when a card is taken out. FTP is left alone: asking would only keep the PSP busy. */
    private suspend fun watch() {
        while (true) {
            delay(4000)
            val current = psp.value ?: continue
            if (current.storage.connection == Connection.FTP || engine.running.value) continue
            val gone = withContext(reading) { runCatching { current.storage.list("") }.isFailure }
            if (gone && psp.value === current) {
                disconnect()
                say("${current.storage.name} was disconnected")
            }
        }
    }

    // ── Library ──

    private fun library() = psp.value?.storage?.let(::Library)

    fun refresh(vararg kinds: Kind = Kind.entries.toTypedArray()) {
        val current = psp.value ?: return
        val library = Library(current.storage)
        _shelves.update { all -> all.mapValues { (kind, shelf) -> if (kind in kinds) shelf.copy(loading = true) else shelf } }
        scope.launch {
            for (kind in kinds) {
                val files = withContext(reading) { runCatching { library.scan(kind) }.onFailure { withContext(Dispatchers.Main) { fail(it) } }.getOrDefault(emptyList()) }
                if (psp.value?.storage !== current.storage) return@launch
                _shelves.update { it + (kind to Shelf(files)) }
            }
            playlistChanges.update { it + 1 }
            val space = withContext(reading) { runCatching { current.storage.space() }.getOrNull() }
            _psp.update { if (it?.storage === current.storage) it.copy(space = space) else it }
        }
    }

    fun isOnPsp(title: String, kind: Kind): Boolean = cleanFilename(title).let { name -> shelves.value[kind]!!.files.any { it.title.equals(name, true) } }

    class Details(val cover: Bitmap?, val artist: String, val seconds: Int)
    private val covers = object : LruCache<String, Details>((Runtime.getRuntime().maxMemory() / 8).toInt()) {
        override fun sizeOf(key: String, value: Details) = 200 + (value.cover?.allocationByteCount ?: 0)
    }

    private fun key(file: MediaFile) = "${file.path}|${file.modified}|${file.size}"
    fun knownDetails(file: MediaFile): Details? = covers[key(file)]

    /** Cover, artist and length. Null over FTP for music, where looking into every song would take minutes. */
    suspend fun details(file: MediaFile): Details? {
        covers[key(file)]?.let { return it }
        val storage = psp.value?.storage ?: return null
        if (storage.connection == Connection.FTP && file.kind == Kind.AUDIO) return null
        return withContext(reading) {
            val library = Library(storage)
            runCatching {
                if (file.kind == Kind.AUDIO) library.tags(file).let { tags -> Details(tags.cover?.let { Library.decode(it, 360) }, tags.artist, tags.seconds) }
                else Details(library.cover(file), "", 0)
            }.getOrNull()?.also { covers.put(key(file), it) }
        }
    }

    /** Runs a change on the PSP, then shows the result; says what went wrong if it did not work. */
    fun edit(kind: Kind, success: String? = null, work: (Library) -> Unit) {
        val library = library() ?: return
        if (engine.running.value) {
            say("Wait for the sync to finish first")
            return
        }
        scope.launch {
            runCatching { withContext(reading) { work(library) } }.onSuccess { success?.let(::say) }.onFailure(::fail)
            refresh(kind)
        }
    }

    fun setCover(file: MediaFile, picture: Uri) = edit(file.kind, "Cover changed") { library ->
        val bytes = app.contentResolver.openInputStream(picture)?.use { it.readBytes() } ?: throw IOException("That picture could not be opened.")
        val image = Library.decode(bytes, 600) ?: throw IOException("That file could not be opened as a picture.")
        library.setCover(file, image, app.cacheDir)
        covers.remove(key(file))
    }

    suspend fun <T> readPlaylists(work: (Library) -> T): T? {
        val library = library() ?: return null
        return withContext(reading) { runCatching { work(library) }.getOrNull() }
    }

    /** Changes playlists right away and tells the screens. */
    fun editPlaylists(success: String? = null, work: (Library) -> Unit) {
        val library = library() ?: return
        scope.launch {
            runCatching { withContext(reading) { work(library) } }.onSuccess { success?.let(::say) }.onFailure(::fail)
            playlistChanges.update { it + 1 }
        }
    }

    // ── Queue ──

    fun queue(items: List<Item>) {
        val added = engine.add(items)
        say(if (added == 0) "Already in the queue" else if (added == 1) "Added to the queue" else "Added $added items to the queue")
    }

    fun queueFiles(files: List<Uri>) {
        scope.launch {
            val items = withContext(Dispatchers.IO) { files.mapNotNull(::describe) }
            if (items.isEmpty()) say("Those files are not music, videos or photos") else queue(items)
        }
    }

    private fun describe(file: Uri): Item? {
        // Keeps access after a restart, for apps that allow it.
        runCatching { app.contentResolver.takePersistableUriPermission(file, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
        val name = if (file.scheme == "file") file.lastPathSegment.orEmpty() else runCatching {
            app.contentResolver.query(file, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull() ?: file.lastPathSegment.orEmpty()
        val kind = Kind.of(runCatching { app.contentResolver.getType(file) }.getOrNull(), name) ?: return null
        return Item(kind, name.substringBeforeLast('.').ifBlank { "Untitled" }, file.toString(), isLocal = true)
    }

    private fun copyFromPhone(source: String, target: File) {
        val input = try {
            app.contentResolver.openInputStream(Uri.parse(source))
        } catch (e: SecurityException) {
            throw IOException("The app can no longer read this file. Add it again.", e)
        } catch (e: java.io.FileNotFoundException) {
            throw IOException("The original file is no longer there.", e)
        } ?: throw IOException("The original file is no longer there.")
        input.use { from -> target.outputStream().use { from.copyTo(it) } }
    }

    fun sync() {
        val storage = psp.value?.storage ?: return say("Connect your PSP first")
        if (engine.items.value.none { it.status == io.github.vmg265.pspms.transfer.Status.QUEUED }) engine.retry()
        if (engine.start(storage) != null) TransferService.start(app)
    }

    private fun finished(summary: Summary) {
        refresh()
        say(
            when {
                summary.stopped -> "Stopped. Unfinished items stay in the queue."
                summary.failed > 0 -> "${summary.failed} could not be copied. Open the queue to see why."
                summary.copied > 0 -> "Copied ${summary.copied} to your PSP"
                else -> "Everything was already there"
            },
        )
    }

    /** Loads a small picture for a queued item, from the internet or the file itself. */
    suspend fun picture(item: Item): Bitmap? = withContext(Dispatchers.IO) {
        if (item.thumbnail.isNotEmpty()) youTube.picture(item.thumbnail)
        else if (item.isLocal && item.kind == Kind.PHOTO) runCatching {
            app.contentResolver.openInputStream(Uri.parse(item.source))?.use { BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = 8 }) }
        }.getOrNull() else null
    }

    fun addSamples() {
        scope.launch {
            say("Making sample files…")
            runCatching { withContext(Dispatchers.IO) { demo.samples(ffmpeg).map { Uri.fromFile(it) } } }.onSuccess(::queueFiles).onFailure(::fail)
        }
    }

    // ── Backup ──

    @Volatile private var stopBackup = false

    private fun phoneFolder(): PspStorage? = settings.value.backupFolder.takeIf { it.isNotEmpty() }?.let { SafStorage(app, Uri.parse(it), "Phone", Connection.FOLDER) }

    fun chooseBackupFolder(tree: Uri) {
        app.contentResolver.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        change { it.copy(backupFolder = tree.toString()) }
    }

    fun compare(toPhone: Boolean, sections: Set<Section>) {
        val card = psp.value?.storage ?: return
        val phone = phoneFolder() ?: return
        _backup.value = BackupState.Comparing
        scope.launch {
            _backup.value = try {
                val plan = withContext(Dispatchers.IO) { if (toPhone) Backup.plan(card, phone, sections) else Backup.plan(phone, card, sections) }
                val place = if (toPhone) "this phone" else "your PSP"
                if (plan.copies.isNotEmpty()) BackupState.Ready(plan, toPhone)
                else BackupState.Finished(if (plan.present > 0) "Nothing to copy: all ${plan.present} files are already on $place." else "There is nothing to copy yet.")
            } catch (e: Exception) {
                BackupState.Finished("Stopped: ${friendlyError(e)}")
            }
        }
    }

    fun runBackup(ready: BackupState.Ready) {
        val card = psp.value?.storage ?: return
        val phone = phoneFolder() ?: return
        stopBackup = false
        _backup.value = BackupState.Copying(0f, "")
        TransferService.start(app)
        scope.launch {
            _backup.value = try {
                withContext(Dispatchers.IO) {
                    val (from, to) = if (ready.toPhone) card to phone else phone to card
                    Backup.run(from, to, ready.plan, { stopBackup }) { p, name -> _backup.value = BackupState.Copying(p, name) }
                }
                BackupState.Finished("Done. ${ready.plan.copies.size} files copied to ${if (ready.toPhone) "this phone" else "your PSP"}.")
            } catch (e: Exception) {
                BackupState.Finished(if (stopBackup) "Stopped. Run it again to copy the rest." else "Stopped: ${friendlyError(e)}")
            }
            refresh()
        }
    }

    fun stopBackup() { stopBackup = true }
    fun forgetBackup() { _backup.value = BackupState.Idle }
}
