package io.github.vmg265.pspms.media

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import io.github.vmg265.pspms.storage.Cancelled
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

data class Found(
    val url: String, val title: String, val artist: String = "", val seconds: Long = 0, val thumbnail: String = "",
    val isPlaylist: Boolean = false, val count: Int = 0,
)

data class Results(val playlist: Found?, val entries: List<Found>, val more: Boolean)

/** YouTube search and downloads. An interface, so the queue can be tested without the internet. */
interface Downloads {
    fun search(query: String, limit: Int = 20): Results
    fun download(url: String, kind: Kind, folder: File, cancelled: () -> Boolean, onProgress: (Float) -> Unit): File
    fun picture(url: String): Bitmap?
}

class YouTube(private val context: Context, private val log: (String) -> Unit = {}) : Downloads {
    private var ready = false

    @Synchronized
    private fun engine(): YoutubeDL {
        val engine = YoutubeDL.getInstance()
        if (!ready) {
            engine.init(context)
            com.yausername.ffmpeg.FFmpeg.getInstance().init(context)
            ready = true
        }
        return engine
    }

    /** YouTube changes often, and an old yt-dlp simply stops working, so it is refreshed once a day. */
    fun updateIfOld() {
        val store = context.getSharedPreferences("youtube", Context.MODE_PRIVATE)
        if (System.currentTimeMillis() - store.getLong("checked", 0) < 24 * 3600 * 1000L) return
        runCatching { engine().updateYoutubeDL(context, YoutubeDL.UpdateChannel.STABLE) }
            .onSuccess {
                store.edit().putLong("checked", System.currentTimeMillis()).apply()
                log("yt-dlp ${engine().versionName(context) ?: ""} is ready")
            }.onFailure { log("Could not update yt-dlp: ${it.message}") }
    }

    private fun json(target: String, vararg options: String): JSONObject {
        val request = YoutubeDLRequest(target).addOption("--flat-playlist").addOption("--dump-single-json").addOption("--no-warnings")
        options.forEach { request.addOption(it) }
        return JSONObject(engine().execute(request, null, null).out)
    }

    override fun search(query: String, limit: Int): Results {
        updateIfOld()
        val text = query.trim()
        if (!isLink(text)) {
            val info = json("ytsearch$limit:$text")
            val entries = entries(info)
            return Results(null, entries, entries.size >= limit)
        }
        val info = json(link(text), *(if ("list=" in text || "/playlist" in text) emptyArray() else arrayOf("--no-playlist")))
        val entries = entries(info)
        if (!info.has("entries")) return Results(null, listOf(found(info)), false)
        val list = found(info)
        return Results(list.copy(url = link(text), isPlaylist = true, count = entries.size, thumbnail = list.thumbnail.ifEmpty { entries.firstOrNull()?.thumbnail ?: "" }), entries, false)
    }

    override fun download(url: String, kind: Kind, folder: File, cancelled: () -> Boolean, onProgress: (Float) -> Unit): File {
        updateIfOld()
        val request = YoutubeDLRequest(url)
            .addOption("--no-playlist").addOption("--no-warnings").addOption("--no-mtime")
            .addOption("-f", if (kind == Kind.AUDIO) "bestaudio/best" else VIDEO_FORMAT)
            .addOption("-o", "${folder.path}/source.%(ext)s")
        val id = UUID.randomUUID().toString()
        // yt-dlp reports only now and then, so stopping must not wait for its next line.
        val watcher = Thread {
            try {
                while (!cancelled()) Thread.sleep(300)
                YoutubeDL.getInstance().destroyProcessById(id)
            } catch (_: InterruptedException) {
            }
        }.apply { isDaemon = true; start() }
        try {
            engine().execute(request, id) { percent, _, _ -> if (percent >= 0) onProgress(percent / 100f) }
        } catch (e: Exception) {
            if (cancelled()) throw Cancelled()
            throw IOException(e.message, e)
        } finally {
            watcher.interrupt()
        }
        if (cancelled()) throw Cancelled()
        return folder.listFiles { f -> f.name.startsWith("source.") }?.maxByOrNull { it.length() }
            ?: throw IOException("YouTube did not return a file for this item.")
    }

    override fun picture(url: String): Bitmap? = fetchPicture(url)

    companion object {
        // The PSP screen is 272 lines tall, so anything above 480p is only extra waiting.
        private const val VIDEO_FORMAT = "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best"

        private val linkPattern = Regex("https?://\\S+", RegexOption.IGNORE_CASE)
        fun isLink(text: String) = linkPattern.containsMatchIn(text)
        /** The link in a text such as the one YouTube shares, which may have a title in front. */
        fun link(text: String) = linkPattern.find(text)?.value ?: text

        fun entries(info: JSONObject): List<Found> {
            val list = info.optJSONArray("entries") ?: return emptyList()
            return (0 until list.length()).mapNotNull { list.optJSONObject(it) }.map(::found)
                .filter { it.url.isNotEmpty() && it.title !in setOf("[Private video]", "[Deleted video]") }
        }

        private fun JSONObject.text(key: String) = if (isNull(key)) "" else optString(key)

        fun found(entry: JSONObject): Found {
            val id = entry.text("id").ifEmpty { entry.text("url") }
            val isList = entry.text("_type") == "playlist" || entry.has("entries") || id.startsWith("PL") || id.startsWith("OL") || id.startsWith("RD")
            val url = entry.text("webpage_url").ifEmpty { entry.text("url") }.takeIf { it.startsWith("http") }
                ?: if (id.isEmpty()) "" else if (isList) "https://www.youtube.com/playlist?list=$id" else "https://www.youtube.com/watch?v=$id"
            val pictures = entry.optJSONArray("thumbnails")?.let { a -> (0 until a.length()).mapNotNull { a.optJSONObject(it) } }.orEmpty().filter { it.text("url").isNotEmpty() }
            val picture = pictures.filter { it.optInt("width") >= 320 }.minByOrNull { it.optInt("width") } ?: pictures.lastOrNull()
            return Found(
                url, entry.text("title").ifEmpty { "Untitled" },
                entry.text("artist").ifEmpty { entry.text("channel") }.ifEmpty { entry.text("uploader") },
                entry.optDouble("duration", 0.0).takeIf { it.isFinite() }?.toLong() ?: 0,
                picture?.text("url") ?: entry.text("thumbnail"), isList || "playlist?list=" in url, entry.optInt("playlist_count"),
            )
        }

        fun fetchPicture(url: String): Bitmap? = runCatching {
            val connection = URL(url).openConnection() as HttpURLConnection
            connection.connectTimeout = 8000
            connection.readTimeout = 8000
            try {
                connection.inputStream.use { BitmapFactory.decodeStream(it) }
            } finally {
                connection.disconnect()
            }
        }.getOrNull()
    }
}

private val friendly = listOf(
    listOf("sign in to confirm", "not a bot") to "YouTube is limiting this connection. Try again later, or switch between Wi-Fi and mobile data.",
    listOf("http error 403", "http error 429") to "YouTube refused the download. Try again in a few minutes.",
    listOf("private video") to "This video is private.",
    listOf("video unavailable", "has been removed") to "This video is no longer available.",
    listOf("confirm your age", "age-restricted") to "This video is age-restricted, so it cannot be downloaded.",
    listOf("failed to resolve", "unable to resolve host", "network is unreachable", "timed out", "unable to connect") to "Could not reach YouTube. Check your internet connection.",
    listOf("no space left", "enospc", "not enough space") to "Not enough space.",
    listOf("input/output error", "eio (") to "The PSP was disconnected during the transfer.",
)

/** Turns an error into something the user can act on. */
fun friendlyError(error: Throwable): String {
    val text = error.message.orEmpty().trim()
    friendly.firstOrNull { (needles, _) -> needles.any { it in text.lowercase() } }?.let { return it.second }
    // yt-dlp prints a whole log; the line that starts with ERROR is the reason.
    val line = text.lines().firstOrNull { it.startsWith("ERROR:") } ?: text.lines().firstOrNull { it.isNotBlank() } ?: return error.javaClass.simpleName
    return line.removePrefix("ERROR:").trim().take(200)
}
