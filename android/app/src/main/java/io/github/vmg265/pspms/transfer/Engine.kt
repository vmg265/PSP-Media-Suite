package io.github.vmg265.pspms.transfer

import android.graphics.Bitmap
import io.github.vmg265.pspms.media.Converter
import io.github.vmg265.pspms.media.Downloads
import io.github.vmg265.pspms.media.Found
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Pictures
import io.github.vmg265.pspms.media.Playlists
import io.github.vmg265.pspms.media.VideoFit
import io.github.vmg265.pspms.media.VideoQuality
import io.github.vmg265.pspms.media.cleanFilename
import io.github.vmg265.pspms.media.friendlyError
import io.github.vmg265.pspms.storage.Cancelled
import io.github.vmg265.pspms.storage.NotEnoughSpace
import io.github.vmg265.pspms.storage.PspStorage
import io.github.vmg265.pspms.media.formatSize
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.util.UUID

enum class Status { QUEUED, WORKING, DONE, SKIPPED, FAILED }
enum class Stage(val label: String) { STARTING("Starting"), READING("Reading playlist"), DOWNLOADING("Downloading"), CONVERTING("Converting"), COPYING("Copying") }

data class Item(
    val kind: Kind,
    val title: String,
    /** A web address, or the content address of a file on the phone when [isLocal]. */
    val source: String,
    val isLocal: Boolean = false,
    val isPlaylist: Boolean = false,
    val artist: String = "",
    val seconds: Long = 0,
    val thumbnail: String = "",
    val count: Int = 0,
    val quality: VideoQuality? = null,
    val fit: VideoFit? = null,
    val id: String = UUID.randomUUID().toString(),
    val status: Status = Status.QUEUED,
    val stage: Stage = Stage.STARTING,
    val step: String = "",
    val progress: Float = 0f,
    val error: String = "",
) {
    val finished get() = status == Status.DONE || status == Status.SKIPPED

    fun reset() = copy(status = Status.QUEUED, stage = Stage.STARTING, step = "", progress = 0f, error = "")

    fun toJson(): JSONObject = JSONObject().put("kind", kind.name).put("title", title).put("source", source).put("local", isLocal)
        .put("playlist", isPlaylist).put("artist", artist).put("seconds", seconds).put("thumbnail", thumbnail).put("count", count)
        .put("quality", quality?.name ?: "").put("fit", fit?.name ?: "")

    companion object {
        fun of(found: Found, kind: Kind) =
            Item(kind, found.title, found.url, isPlaylist = found.isPlaylist, artist = found.artist, seconds = found.seconds, thumbnail = found.thumbnail, count = found.count)

        fun of(json: JSONObject) = Item(
            Kind.valueOf(json.getString("kind")), json.getString("title"), json.getString("source"), json.optBoolean("local"),
            json.optBoolean("playlist"), json.optString("artist"), json.optLong("seconds"), json.optString("thumbnail"), json.optInt("count"),
            VideoQuality.entries.firstOrNull { it.name == json.optString("quality") }, VideoFit.entries.firstOrNull { it.name == json.optString("fit") },
        )
    }
}

enum class Existing(val label: String) { SKIP("Keep the one on the PSP"), REPLACE("Replace it"), KEEP_BOTH("Keep both") }

data class Options(
    val quality: VideoQuality = VideoQuality.STANDARD, val fit: VideoFit = VideoFit.FIT, val bitrate: Int = 192,
    val existing: Existing = Existing.SKIP, val jobs: Int = 2,
)

data class Summary(val copied: Int, val skipped: Int, val failed: Int, val stopped: Boolean)

/** The queue: downloads, converts and copies items onto the PSP. It knows nothing about the screen. */
class Engine(
    private val scope: CoroutineScope,
    private val workRoot: File,
    private val saved: File,
    private val converter: () -> Converter,
    private val downloads: Downloads,
    /** Copies a file from the phone into the work folder, since FFmpeg needs a real file. */
    private val fetchLocal: (source: String, target: File) -> Unit,
    private val options: () -> Options,
    private val log: (String) -> Unit = {},
) {
    private val list = MutableStateFlow<List<Item>>(emptyList())
    val items: StateFlow<List<Item>> = list.asStateFlow()
    private val active = MutableStateFlow(false)
    val running: StateFlow<Boolean> = active.asStateFlow()

    var onFinished: (Summary) -> Unit = {}

    private val lock = Any()
    private val copyLock = Any() // one file at a time is fastest over USB, and all FTP servers on the PSP allow
    @Volatile private var stopping = false
    private val claimed = HashMap<String, String>()
    private var taken = HashMap<Kind, MutableSet<String>>()

    init {
        runCatching {
            val stored = JSONArray(saved.readText())
            list.value = (0 until stored.length()).map { Item.of(stored.getJSONObject(it)) }
        }
        workRoot.deleteRecursively()
    }

    // ── The queue ──

    /** Adds items, ignoring ones already waiting. Returns how many were added. */
    fun add(new: List<Item>): Int = change { items ->
        val waiting = items.filterNot { it.finished }.map { it.source to it.kind }.toMutableSet()
        items + new.filter { waiting.add(it.source to it.kind) }
    }

    /** Takes an item out. If it is being worked on, that work stops. */
    fun remove(id: String) { change { items -> items.filterNot { it.id == id } } }
    fun clear(finishedOnly: Boolean = false) { change { items -> items.filter { it.status == Status.WORKING || finishedOnly && !it.finished } } }
    fun moveToTop(id: String) { change { items -> items.sortedBy { it.id != id } } }
    fun retry(id: String? = null) { change { items -> items.map { if (it.status == Status.FAILED && id in listOf(null, it.id)) it.reset() else it } } }
    fun configure(id: String, quality: VideoQuality? = null, fit: VideoFit? = null) {
        change { items -> items.map { if (it.id == id) it.copy(quality = quality ?: it.quality, fit = fit ?: it.fit) else it } }
    }

    private fun change(edit: (List<Item>) -> List<Item>): Int = synchronized(lock) {
        val before = list.value
        val after = edit(before)
        list.value = after
        runCatching {
            saved.parentFile?.mkdirs()
            val temporary = File(saved.path + ".tmp")
            temporary.writeText(JSONArray(after.filterNot { it.finished }.map { it.toJson() }).toString())
            temporary.renameTo(saved)
        }
        after.size - before.size
    }

    private fun update(id: String, edit: (Item) -> Item) = list.update { items -> items.map { if (it.id == id) edit(it) else it } }

    // ── Running ──

    /** Starts copying to [storage]. Items added while it runs are picked up too. */
    fun start(storage: PspStorage): Job? = synchronized(lock) {
        if (active.value || list.value.none { it.status == Status.QUEUED }) return null
        active.value = true
        stopping = false
        claimed.clear()
        taken.clear()
        val totals = IntArray(3)
        scope.launch(Dispatchers.IO) {
            val workers = List(options().jobs.coerceIn(1, 4)) {
                launch {
                    while (true) {
                        val item = next() ?: break
                        val result = process(item, storage)
                        synchronized(totals) {
                            when (result) { Status.DONE -> totals[0]++; Status.SKIPPED -> totals[1]++; Status.FAILED -> totals[2]++; else -> {} }
                        }
                    }
                }
            }
            workers.joinAll()
            active.value = false
            workRoot.deleteRecursively()
            onFinished(Summary(totals[0], totals[1], totals[2], stopping))
        }
    }

    /** Stops soon; unfinished items go back in the queue. */
    fun stop() { stopping = true }

    private fun next(): Item? = synchronized(lock) {
        if (stopping) return null
        val item = list.value.firstOrNull { it.status == Status.QUEUED } ?: return null
        update(item.id) { it.copy(status = Status.WORKING) }
        item
    }

    private class AlreadyThere(val path: String) : Exception()

    private fun process(item: Item, storage: PspStorage): Status {
        val cancelled = { stopping || list.value.none { it.id == item.id } }
        val folder = File(workRoot, item.id).apply { deleteRecursively(); mkdirs() }
        val result = try {
            if (item.isPlaylist) copyPlaylist(item, storage, folder, cancelled) else copyOne(item, storage, folder, cancelled, reporter(item))
            item.copy(status = Status.DONE, progress = 1f)
        } catch (_: AlreadyThere) {
            item.copy(status = Status.SKIPPED, progress = 1f)
        } catch (e: Throwable) {
            if (cancelled()) item.reset() else item.copy(status = Status.FAILED, error = explain(e))
        } finally {
            folder.deleteRecursively()
        }
        change { items -> items.map { if (it.id == item.id) it.copy(status = result.status, progress = result.progress, error = result.error, step = "") else it } }
        when (result.status) {
            Status.DONE -> log("Copied: ${item.title}")
            Status.SKIPPED -> log("Already on the PSP: ${item.title}")
            Status.FAILED -> log("Failed: ${item.title}: ${result.error}")
            else -> {}
        }
        return result.status
    }

    private fun explain(e: Throwable) = when (e) {
        is NotEnoughSpace -> "Not enough space on the PSP. This file needs ${formatSize(e.needed)}."
        is OutOfMemoryError -> "The phone ran out of memory."
        else -> friendlyError(e)
    }

    /** Maps an item's stages onto a single 0..1 bar. */
    private fun reporter(item: Item, start: Float = 0f, span: Float = 1f, step: String = ""): (Stage, Float) -> Unit {
        var lastStage: Stage? = null
        var last = -1f
        return { stage, p ->
            val (offset, weight) = when (stage) {
                Stage.DOWNLOADING -> 0f to 0.45f
                Stage.CONVERTING -> if (item.isLocal) 0.05f to 0.75f else 0.45f to 0.4f
                Stage.COPYING -> if (item.isLocal) 0.8f to 0.2f else 0.85f to 0.15f
                else -> 0f to 0f
            }
            val progress = start + span * (offset + weight * p)
            if (stage != lastStage || progress - last >= 0.01f) {
                lastStage = stage
                last = progress
                update(item.id) { it.copy(stage = stage, progress = progress, step = step) }
            }
        }
    }

    /** Converts and copies one song, video or photo. Returns its path on the PSP. */
    private fun copyOne(
        item: Item, storage: PspStorage, folder: File, cancelled: () -> Boolean, report: (Stage, Float) -> Unit,
        title: String = item.title, source: String = item.source, artist: String = item.artist, thumbnail: String = item.thumbnail, album: String = "PSP Media Suite",
    ): String {
        val settings = options()
        val path = claim(storage, item.kind, cleanFilename(title), source, settings.existing)
        val input = if (item.isLocal) {
            report(Stage.CONVERTING, 0f)
            File(folder, "source").also { fetchLocal(source, it) }
        } else {
            report(Stage.DOWNLOADING, 0f)
            downloads.download(source, item.kind, folder, cancelled) { report(Stage.DOWNLOADING, it) }
        }
        if (cancelled()) throw Cancelled()
        report(Stage.CONVERTING, 0f)
        val output = File(folder, "out.${item.kind.extension}")
        val converting = { p: Float -> report(Stage.CONVERTING, p) }
        var picture: Bitmap? = null
        when (item.kind) {
            Kind.AUDIO -> converter().audio(
                input, output, title, artist.ifEmpty { if (item.isLocal) "" else "YouTube" }, if (item.isLocal) "" else album,
                if (thumbnail.isEmpty()) null else downloads.picture(thumbnail), keepTags = item.isLocal, settings.bitrate, cancelled, converting,
            )
            Kind.VIDEO -> {
                converter().video(input, output, item.quality ?: settings.quality, item.fit ?: settings.fit, cancelled, converting)
                picture = (if (thumbnail.isEmpty()) null else downloads.picture(thumbnail)) ?: converter().frame(output, folder)
            }
            Kind.PHOTO -> Pictures.convertPhoto(input, output)
        }
        input.delete()
        synchronized(copyLock) {
            if (cancelled()) throw Cancelled()
            report(Stage.COPYING, 0f)
            picture?.let {
                val thm = Pictures.thumbnail(it)
                storage.write(path.substringBeforeLast('.') + ".thm", ByteArrayInputStream(thm), thm.size.toLong())
            }
            output.inputStream().use { storage.write(path, it, output.length(), cancelled) { p -> report(Stage.COPYING, p) } }
        }
        return path
    }

    private fun copyPlaylist(item: Item, storage: PspStorage, folder: File, cancelled: () -> Boolean) {
        update(item.id) { it.copy(stage = Stage.READING) }
        val entries = downloads.search(item.source).entries
        if (entries.isEmpty()) throw IOException("This playlist is empty or private.")
        val paths = ArrayList<String>()
        var failed = 0
        entries.forEachIndexed { n, entry ->
            if (cancelled()) throw Cancelled()
            val work = File(folder, "$n").apply { mkdirs() }
            val report = reporter(item, n / entries.size.toFloat(), 1f / entries.size, "${n + 1} of ${entries.size}")
            try {
                paths += copyOne(item, storage, work, cancelled, report, entry.title, entry.url, entry.artist, entry.thumbnail, item.title)
            } catch (there: AlreadyThere) {
                paths += there.path
            } catch (e: Exception) {
                if (cancelled()) throw e
                storage.list("") // when the PSP itself is gone, fail now instead of once for every song
                failed++
                log("Failed: ${entry.title}: ${explain(e)}")
            } finally {
                work.deleteRecursively()
            }
        }
        if (paths.isNotEmpty()) synchronized(copyLock) { Playlists(storage).write(item.kind, cleanFilename(item.title), paths.map(Playlists::line)) }
        if (failed > 0) throw IOException("$failed of ${entries.size} could not be copied. Try again to fetch the rest.")
    }

    /** Picks the file name, following the user's choice for files that are already there. */
    private fun claim(storage: PspStorage, kind: Kind, title: String, source: String, existing: Existing): String = synchronized(claimed) {
        // The folder is read once per run: over Wi-Fi, asking for every song would take longer than copying it.
        val names = taken.getOrPut(kind) { storage.list(kind.folder).map { it.name.lowercase() }.toMutableSet() }
        fun name(n: Int) = if (n == 1) "$title.${kind.extension}" else "$title ($n).${kind.extension}"
        val owner = claimed["${kind.folder}/${name(1)}".lowercase()]
        val clash = owner != null && owner != source // two items with one title must not overwrite each other
        val exists = name(1).lowercase() in names
        if (exists && owner == null && existing == Existing.SKIP) throw AlreadyThere("${kind.folder}/${name(1)}")
        var n = 1
        if (clash || exists && owner == null && existing == Existing.KEEP_BOTH) while (n == 1 || name(n).lowercase() in names) n++
        names += name(n).lowercase()
        "${kind.folder}/${name(n)}".also { claimed[it.lowercase()] = source }
    }
}
