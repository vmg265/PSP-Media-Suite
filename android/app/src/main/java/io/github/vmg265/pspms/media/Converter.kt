package io.github.vmg265.pspms.media

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import java.io.File
import java.io.IOException

enum class VideoQuality(val label: String, val video: Int, val audio: Int) {
    COMPACT("Compact", 512, 96), STANDARD("Standard", 768, 128), HIGH("High", 1500, 128),
}

/** out_range: phones often record full-range colour, which the PSP would show with the wrong contrast. */
enum class VideoFit(val label: String, val filter: String) {
    FIT("Fit (black bars)", "scale=480:272:force_original_aspect_ratio=decrease:force_divisible_by=2:out_range=tv,pad=480:272:(ow-iw)/2:(oh-ih)/2,setsar=1"),
    FILL("Fill (crop edges)", "scale=480:272:force_original_aspect_ratio=increase:out_range=tv,crop=480:272,setsar=1"),
    STRETCH("Stretch", "scale=480:272:out_range=tv,setsar=1"),
}

/** Makes PSP-ready files. The settings match the desktop app's core/transcoder.py. */
class Converter(private val ffmpeg: Ffmpeg) {

    /** Makes an MP3 and tags it. Music the user already had keeps its own title, artist and cover. */
    fun audio(
        source: File, target: File, title: String, artist: String, album: String, cover: Bitmap?, keepTags: Boolean, bitrate: Int,
        cancelled: () -> Boolean, onProgress: (Float) -> Unit,
    ) {
        val info = ffmpeg.probe(source)
        if (info.audio == null) throw IOException("This file has no audio in it.")
        val folder = target.parentFile!!
        if (info.isPspAudio) {
            source.copyTo(target, overwrite = true)
        } else {
            ffmpeg.run(
                listOf("-i", source.path, "-vn", "-map", "0:a:0", "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "${bitrate}k",
                    "-id3v2_version", "3", target.path),
                folder, info.seconds, cancelled, onProgress,
            )
        }
        val old = if (keepTags) target.inputStream().use { Id3.read(it) } else Tags()
        val art = old.cover ?: (cover ?: if (keepTags) frame(source, folder) else null)?.let { Pictures.albumArt(it) }
        Id3.write(target, Tags(old.title.ifEmpty { title }, old.artist.ifEmpty { artist }, old.album.ifEmpty { album }, art))
    }

    /** Makes an MP4: H.264 Baseline 3.0 at 480x272, at most 29.97 frames a second, with stereo AAC. */
    fun video(source: File, target: File, quality: VideoQuality, fit: VideoFit, cancelled: () -> Boolean, onProgress: (Float) -> Unit) {
        val info = ffmpeg.probe(source)
        if (info.video == null) throw IOException("This file has no video in it.")
        if (info.isPspVideo) {
            source.copyTo(target, overwrite = true)
            return
        }
        ffmpeg.run(
            listOf("-i", source.path, "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-profile:v", "baseline", "-level", "3.0",
                "-preset", "veryfast", "-pix_fmt", "yuv420p", "-color_range", "tv", "-vf", fit.filter, "-fpsmax", "30000/1001",
                "-b:v", "${quality.video}k", "-maxrate", "${quality.video * 2}k", "-bufsize", "${quality.video * 4}k",
                "-c:a", "aac", "-ac", "2", "-b:a", "${quality.audio}k", "-ar", "48000", "-movflags", "+faststart", target.path),
            target.parentFile!!, info.seconds, cancelled, onProgress,
        )
    }

    /** A still from a video, or the picture embedded in a song; null when there is none. */
    fun frame(source: File, workFolder: File): Bitmap? {
        val picture = File(workFolder, "frame.png")
        for (at in listOf("5", "0")) { // short clips have nothing at 5 s
            picture.delete()
            runCatching { ffmpeg.run(listOf("-ss", at, "-i", source.path, "-frames:v", "1", picture.path), workFolder) }
            BitmapFactory.decodeFile(picture.path)?.let { return it }
        }
        return null
    }
}
