package io.github.vmg265.pspms.media

import android.content.Context
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import io.github.vmg265.pspms.storage.Cancelled
import org.json.JSONObject
import java.io.File
import java.io.IOException

/** Runs the FFmpeg that comes with the app. */
class Ffmpeg(private val ffmpeg: String, private val ffprobe: String, private val environment: Map<String, String> = emptyMap()) {

    class Info(json: JSONObject) {
        private val streams = json.optJSONArray("streams")
        private val format = json.optJSONObject("format") ?: JSONObject()
        private fun stream(type: String) = (0 until (streams?.length() ?: 0)).map { streams!!.getJSONObject(it) }
            .firstOrNull { it.optString("codec_type") == type && it.optJSONObject("disposition")?.optInt("attached_pic") != 1 }

        val audio = stream("audio")
        val video = stream("video")
        val seconds = format.optDouble("duration", 0.0).takeIf { it.isFinite() } ?: 0.0
        private val container = format.optString("format_name")

        /** MP3s like this play on the PSP as they are, so converting them would only lose quality. */
        val isPspAudio get() = audio?.optString("codec_name") == "mp3" && audio.optString("sample_rate") in setOf("44100", "48000") && "mp3" in container

        private val framesPerSecond: Double get() {
            val (n, d) = (video?.optString("avg_frame_rate") ?: "0/1").split('/').map { it.toDoubleOrNull() ?: 0.0 } + 1.0
            return if (d > 0) n / d else 0.0
        }

        val isPspVideo get() = video != null && "mp4" in container && video.optString("codec_name") == "h264" &&
            "Baseline" in video.optString("profile") && video.optString("pix_fmt") == "yuv420p" && video.optInt("level", 99) in 1..30 &&
            video.optInt("width") == 480 && video.optInt("height") == 272 && framesPerSecond > 0 && framesPerSecond <= 30 &&
            (audio == null || audio.optString("codec_name") == "aac" && audio.optInt("channels", 9) <= 2)
    }

    private fun start(command: List<String>, errors: File) = ProcessBuilder(command).redirectError(errors).apply { environment().putAll(environment) }.start()

    fun probe(file: File): Info {
        val errors = File.createTempFile("probe", ".log", file.parentFile)
        try {
            val process = start(listOf(ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", file.path), errors)
            val text = process.inputStream.bufferedReader().use { it.readText() }
            if (process.waitFor() != 0) throw IOException("Not a readable media file.")
            return Info(JSONObject(text))
        } finally {
            errors.delete()
        }
    }

    /** Runs FFmpeg to the end, reporting 0..1, or stops it when [cancelled] turns true. */
    fun run(arguments: List<String>, workFolder: File, seconds: Double = 0.0, cancelled: () -> Boolean = { false }, onProgress: (Float) -> Unit = {}) {
        val errors = File.createTempFile("ffmpeg", ".log", workFolder)
        val process = start(listOf(ffmpeg, "-y", "-nostdin", "-v", "error", "-progress", "pipe:1") + arguments, errors)
        try {
            process.inputStream.bufferedReader().forEachLine { line ->
                if (cancelled()) throw Cancelled()
                val done = if (line.startsWith("out_time_us=")) line.substringAfter('=').toLongOrNull() else null
                if (done != null && seconds > 0) onProgress((done / 1e6 / seconds).toFloat().coerceIn(0f, 1f))
            }
            if (process.waitFor() != 0) {
                throw IOException("Conversion failed: ${errors.readLines().lastOrNull { it.isNotBlank() } ?: "unknown FFmpeg error"}")
            }
        } finally {
            process.destroy()
            errors.delete()
        }
    }

    companion object {
        /** Unpacks FFmpeg on first use and finds out where Android put it. */
        @Synchronized
        fun prepare(context: Context): Ffmpeg {
            YoutubeDL.getInstance().init(context) // unpacks libraries that FFmpeg needs as well
            FFmpeg.getInstance().init(context)
            val programs = context.applicationInfo.nativeLibraryDir
            val packages = File(context.noBackupFilesDir, "${YoutubeDL.baseName}/packages")
            val libraries = listOf("python", "ffmpeg").joinToString(":") { "$packages/$it/usr/lib" }
            return Ffmpeg("$programs/libffmpeg.so", "$programs/libffprobe.so", mapOf("LD_LIBRARY_PATH" to libraries, "TMPDIR" to context.cacheDir.path))
        }
    }
}
