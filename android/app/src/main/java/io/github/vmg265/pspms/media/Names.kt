package io.github.vmg265.pspms.media

import java.util.Locale

enum class Kind(val folder: String, val extension: String, val readable: Set<String>) {
    AUDIO("MUSIC", "mp3", setOf("mp3", "m4a", "mp4", "aa3", "oma", "wav", "wma")),
    VIDEO("VIDEO", "mp4", setOf("mp4", "m4v", "avi", "mkv", "mov")),
    PHOTO("PICTURE", "jpg", setOf("jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff"));

    val hasPlaylists get() = this != PHOTO

    companion object {
        private val importable = mapOf(
            AUDIO to setOf("mp3", "m4a", "aac", "flac", "ogg", "opus", "wav", "wma"),
            VIDEO to setOf("mp4", "m4v", "mkv", "avi", "mov", "webm", "wmv", "flv", "mpg", "mpeg", "ts", "3gp"),
            PHOTO to setOf("jpg", "jpeg", "png", "gif", "bmp", "webp", "heic", "heif"),
        )

        /** What a file on the phone would become on the PSP, from its type or else its name. */
        fun of(mimeType: String?, name: String): Kind? = when {
            mimeType?.startsWith("audio/") == true || mimeType == "application/ogg" -> AUDIO
            mimeType?.startsWith("video/") == true -> VIDEO
            mimeType?.startsWith("image/") == true -> PHOTO
            else -> importable.entries.firstOrNull { name.substringAfterLast('.', "").lowercase() in it.value }?.key
        }
    }
}

/**
 * Turns a title into a name that is safe on the Memory Stick.
 *
 * It has to give the same result as clean_filename in the desktop app, so that either app
 * recognises what the other one copied.
 */
fun cleanFilename(name: String, maxLength: Int = 100): String {
    val safe = StringBuilder()
    var length = 0
    var i = 0
    while (i < name.length && length < maxLength) { // whole characters, so an emoji is never cut in half
        val c = name.codePointAt(i)
        i += Character.charCount(c)
        if (Character.isLetterOrDigit(c) || c == ' '.code || c == '.'.code || c == '-'.code || c == '_'.code) {
            safe.appendCodePoint(c)
            length++
        }
    }
    return safe.toString().trim().trimEnd('.', ' ').ifEmpty { "Untitled" }
}

fun formatTime(seconds: Number?): String {
    val s = seconds?.toLong() ?: 0
    return when {
        s <= 0 -> ""
        s >= 3600 -> String.format(Locale.ROOT, "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60)
        else -> String.format(Locale.ROOT, "%d:%02d", s / 60, s % 60)
    }
}

fun formatSize(bytes: Long): String = when {
    bytes < 1024 -> "$bytes B"
    bytes < 1024 * 1024 -> "${Math.round(bytes / 1024.0)} KB"
    bytes < 1024L * 1024 * 1024 -> String.format(Locale.ROOT, "%.1f MB", bytes / 1048576.0)
    else -> String.format(Locale.ROOT, "%.1f GB", bytes / 1073741824.0)
}
