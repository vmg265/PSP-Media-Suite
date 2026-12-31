package io.github.vmg265.pspms.storage

import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream

/** How the app reaches a PSP. */
enum class Connection { USB, SD_CARD, FTP, FOLDER, DEMO }

data class Entry(val name: String, val isFolder: Boolean, val size: Long = 0, val modified: Long = 0)

data class Space(val total: Long, val free: Long)

class NotEnoughSpace(val needed: Long) : IOException("Not enough space on the PSP")
class FileTooLarge : IOException("This file is over 4 GB, the largest size a Memory Stick can hold.")
class Cancelled : IOException("Cancelled")

/**
 * A PSP's storage, whichever way it is connected.
 *
 * Paths are relative to the top of the Memory Stick and use forward slashes, such as
 * "MUSIC/Song.mp3". Calls block, so they belong on a background thread.
 */
abstract class PspStorage(val id: String, val name: String, val connection: Connection) {
    /** The folder's contents; empty when the folder does not exist. */
    abstract fun list(path: String): List<Entry>
    abstract fun open(path: String): InputStream
    abstract fun delete(path: String)
    abstract fun rename(path: String, newName: String)
    abstract fun makeFolder(path: String)
    /** Total and free space, or null when the connection cannot tell (FTP). */
    abstract fun space(): Space?
    open fun close() {}

    /** Writes the whole stream to a new file, reporting bytes done. Must replace an existing file. */
    protected abstract fun put(path: String, source: InputStream, size: Long, onBytes: (Long) -> Unit)

    /** Largest number of files worth copying at the same time. */
    open val parallelCopies get() = 1

    fun find(path: String): Entry? {
        val name = path.substringAfterLast('/')
        // The Memory Stick is FAT, where names differing only in case are the same file.
        return list(path.substringBeforeLast('/', "")).firstOrNull { it.name.equals(name, ignoreCase = true) }
    }

    fun read(path: String): ByteArray = open(path).use { it.readBytes() }

    /**
     * Copies a file onto the PSP. It gets a temporary name until it is complete, so a pulled cable
     * never leaves half a song under the real name.
     */
    fun write(
        path: String, source: InputStream, size: Long,
        cancelled: () -> Boolean = { false }, onProgress: (Float) -> Unit = {},
    ) {
        if (size >= 4L * 1024 * 1024 * 1024) throw FileTooLarge()
        space()?.let { if (it.free < size + 4L * 1024 * 1024) throw NotEnoughSpace(size) }
        val folder = path.substringBeforeLast('/', "")
        if (folder.isNotEmpty()) makeFolder(folder)
        val temporary = "$path.part"
        try {
            put(temporary, source, size) { done ->
                if (cancelled()) throw Cancelled()
                onProgress(if (size > 0) (done.toFloat() / size).coerceIn(0f, 1f) else 1f)
            }
            find(path)?.let { delete(path) }
            rename(temporary, path.substringAfterLast('/'))
        } catch (e: Throwable) {
            runCatching { delete(temporary) }
            throw e
        }
    }

    protected fun missing(path: String): Nothing = throw FileNotFoundException("${path.substringAfterLast('/')} is no longer on the PSP")
}

/** Copies a stream, calling back after every block so progress shows and copying can stop. */
internal fun InputStream.pump(into: java.io.OutputStream, block: Int = 256 * 1024, onBytes: (Long) -> Unit) {
    val buffer = ByteArray(block)
    var done = 0L
    while (true) {
        val n = read(buffer)
        if (n < 0) break
        into.write(buffer, 0, n)
        done += n
        onBytes(done)
    }
}
