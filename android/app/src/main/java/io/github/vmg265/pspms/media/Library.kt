package io.github.vmg265.pspms.media

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import io.github.vmg265.pspms.storage.PspStorage
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException

/** A file on the PSP. [path] is relative to the top of the Memory Stick. */
data class MediaFile(val path: String, val kind: Kind, val size: Long, val modified: Long) {
    val name get() = path.substringAfterLast('/')
    val title get() = name.substringBeforeLast('.')
    val folder get() = path.substringBeforeLast('/', "").substringAfter('/', "")
}

/** Browsing and editing the media on a PSP. */
class Library(private val storage: PspStorage) {
    val playlists = Playlists(storage)

    /** Every media file, including the sub-folders the PSP shows as groups. */
    fun scan(kind: Kind, depth: Int = 2): List<MediaFile> {
        fun walk(folder: String, levels: Int): List<MediaFile> = storage.list(folder).filterNot { it.name.startsWith(".") }.flatMap {
            val path = "$folder/${it.name}"
            when {
                it.isFolder -> if (levels > 0) walk(path, levels - 1) else emptyList()
                it.name.substringAfterLast('.', "").lowercase() in kind.readable -> listOf(MediaFile(path, kind, it.size, it.modified))
                else -> emptyList()
            }
        }
        return walk(kind.folder, depth).sortedBy { it.name.lowercase() }
    }

    fun tags(file: MediaFile): Tags =
        if (file.path.endsWith(".mp3", true)) storage.open(file.path).use { Id3.read(it, file.size) } else Tags()

    private fun thm(path: String): String? = storage.find(path.substringBeforeLast('.') + ".thm")?.let { path.substringBeforeLast('/') + "/" + it.name }

    /** Album art, video thumbnail or the photo itself, at roughly the size asked for. */
    fun cover(file: MediaFile, size: Int = 360): Bitmap? = runCatching {
        val data = when (file.kind) {
            Kind.AUDIO -> tags(file).cover
            Kind.VIDEO -> thm(file.path)?.let { storage.read(it) }
            Kind.PHOTO -> if (file.size < 20 * 1024 * 1024) storage.read(file.path) else null
        }
        data?.let { decode(it, size) }
    }.getOrNull()

    /** Renames a file with its thumbnail, title and playlist entries. Never overwrites. */
    fun rename(file: MediaFile, newTitle: String): String {
        val title = cleanFilename(newTitle)
        val folder = file.path.substringBeforeLast('/')
        val name = "$title.${file.name.substringAfterLast('.')}"
        val target = "$folder/$name"
        if (target == file.path) return target
        if (!target.equals(file.path, true) && storage.find(target) != null) throw IOException("“$name” already exists.")
        val thumbnail = if (file.kind == Kind.VIDEO) thm(file.path) else null
        storage.rename(file.path, name)
        thumbnail?.let { storage.rename(it, "$title.${it.substringAfterLast('.')}") }
        if (file.kind.hasPlaylists) playlists.replace(file.kind, mapOf(file.path to target))
        return target
    }

    /** Deletes files with their thumbnails and takes them out of playlists. */
    fun delete(files: List<MediaFile>) {
        val gone = ArrayList<MediaFile>()
        try {
            for (file in files) {
                val thumbnail = if (file.kind == Kind.VIDEO) thm(file.path) else null
                storage.delete(file.path)
                gone += file
                thumbnail?.let { storage.delete(it) }
            }
        } finally { // keep playlists right even when a later file fails
            gone.filter { it.kind.hasPlaylists }.groupBy { it.kind }.forEach { (kind, list) -> playlists.replace(kind, list.associate { it.path to null }) }
        }
    }

    /** Replaces the album art of an MP3, or the picture next to a video. */
    fun setCover(file: MediaFile, picture: Bitmap, workFolder: File) {
        if (file.kind == Kind.VIDEO) {
            val jpeg = Pictures.thumbnail(picture)
            storage.write(thm(file.path) ?: (file.path.substringBeforeLast('.') + ".thm"), ByteArrayInputStream(jpeg), jpeg.size.toLong())
            return
        }
        if (!file.path.endsWith(".mp3", true)) throw IOException("Only MP3 files can hold album art.")
        val copy = File.createTempFile("cover", ".mp3", workFolder)
        try {
            storage.open(file.path).use { input -> copy.outputStream().use { input.copyTo(it) } }
            val old = copy.inputStream().use { Id3.read(it) }
            Id3.write(copy, Tags(old.title, old.artist, old.album, Pictures.albumArt(picture)))
            copy.inputStream().use { storage.write(file.path, it, copy.length()) }
        } finally {
            copy.delete()
        }
    }

    companion object {
        fun decode(data: ByteArray, size: Int): Bitmap? {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(data, 0, data.size, bounds)
            var sample = 1
            while (minOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= size) sample *= 2
            return BitmapFactory.decodeByteArray(data, 0, data.size, BitmapFactory.Options().apply { inSampleSize = sample })
        }
    }
}

/**
 * The PSP menu's playlists: UTF-8 .m3u8 files with lines such as \MUSIC\Song.mp3.
 * The desktop app writes the same format.
 */
class Playlists(private val storage: PspStorage) {
    private fun folder(kind: Kind) = "PSP/PLAYLIST/${kind.folder}"
    private fun path(kind: Kind, name: String) = "${folder(kind)}/$name.m3u8"

    fun names(kind: Kind): List<String> = storage.list(folder(kind))
        .filter { !it.isFolder && !it.name.startsWith(".") && it.name.endsWith(".m3u8", true) }
        .map { it.name.substringBeforeLast('.') }.sortedBy { it.lowercase() }

    fun read(kind: Kind, name: String): List<String> = String(storage.read(path(kind, name)), Charsets.UTF_8).removePrefix("\uFEFF")
        .lines().map { it.trim() }.filter { it.isNotEmpty() && !it.startsWith("#") }

    fun write(kind: Kind, name: String, lines: List<String>) {
        // A blank line instead of nothing: a file without any content is awkward to store over direct USB.
        val data = lines.joinToString("\n").ifEmpty { "\n" }.toByteArray()
        storage.write(path(kind, name), ByteArrayInputStream(data), data.size.toLong())
    }

    fun create(kind: Kind, name: String): String {
        val clean = cleanFilename(name)
        if (storage.find(path(kind, clean)) != null) throw IOException("A playlist called “$clean” already exists.")
        write(kind, clean, emptyList())
        return clean
    }

    fun rename(kind: Kind, old: String, new: String): String {
        val clean = cleanFilename(new)
        if (clean == old) return old
        if (!clean.equals(old, true) && storage.find(path(kind, clean)) != null) throw IOException("A playlist called “$clean” already exists.")
        storage.rename(path(kind, old), "$clean.m3u8")
        return clean
    }

    fun delete(kind: Kind, name: String) = storage.delete(path(kind, name))

    /** Adds songs that are not in the playlist yet. Returns how many were added. */
    fun add(kind: Kind, name: String, paths: List<String>): Int {
        val lines = read(kind, name)
        val there = lines.map(::normal).toSet()
        val new = paths.map(::line).filter { normal(it) !in there }
        if (new.isNotEmpty()) write(kind, name, lines + new)
        return new.size
    }

    /** Points entries at a new path, or drops them when the new path is null, in every playlist. */
    fun replace(kind: Kind, changes: Map<String, String?>) {
        val byLine = changes.entries.associate { normal(line(it.key)) to it.value?.let(::line) }
        for (name in names(kind)) {
            val lines = read(kind, name)
            val updated = lines.mapNotNull { if (normal(it) in byLine) byLine[normal(it)] else it }
            if (updated != lines) write(kind, name, updated)
        }
    }

    companion object {
        fun line(path: String) = "\\" + path.replace('/', '\\')

        /** Compares lines the way FAT does: any slash, any case, with or without ms0:. */
        fun normal(line: String) = "\\" + line.trim().replace(Regex("^(ms0|ef0):", RegexOption.IGNORE_CASE), "").replace('/', '\\').trimStart('\\').lowercase()

        /** Pairs each line with its file; null marks a song that is no longer on the PSP. */
        fun resolve(lines: List<String>, files: List<MediaFile>): List<Pair<String, MediaFile?>> {
            val byLine = files.associateBy { normal(line(it.path)) }
            return lines.map { it to byLine[normal(it)] }
        }
    }
}
