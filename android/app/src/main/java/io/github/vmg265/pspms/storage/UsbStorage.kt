package io.github.vmg265.pspms.storage

import me.jahnen.libaums.core.UsbMassStorageDevice
import me.jahnen.libaums.core.fs.FileSystem
import me.jahnen.libaums.core.fs.UsbFile
import me.jahnen.libaums.core.fs.UsbFileInputStream
import me.jahnen.libaums.core.fs.UsbFileOutputStream
import java.io.IOException
import java.io.InputStream

/**
 * Talks to the PSP over USB OTG without Android's help, for phones that do not mount it themselves.
 *
 * The app reads the FAT file system directly, so nothing else can touch it at the same time: every
 * call holds one lock, and [close] must run before the cable comes out.
 */
class UsbStorage(private val mount: () -> FileSystem, name: String, private val device: UsbMassStorageDevice? = null) :
    PspStorage("usb:$name", name, Connection.USB) {

    private val lock = Any()
    private var mounted: FileSystem? = null
    private val fileSystem get() = mounted ?: mount().also { mounted = it }

    /**
     * libaums remembers files by path, also after they were renamed or deleted. A new file under an
     * old path would then be read and written through the old one's record, which can damage the
     * Memory Stick. Reading the file system afresh after such changes rules that out.
     */
    private fun forgetFiles() { mounted = null }

    private fun <T> locked(work: () -> T): T = synchronized(lock) {
        try {
            work()
        } catch (e: IOException) {
            throw e
        } catch (e: RuntimeException) { // the driver throws these when the cable is pulled
            throw IOException("The PSP was disconnected.", e)
        }
    }

    private fun child(folder: UsbFile, name: String) = folder.listFiles().firstOrNull { it.name.equals(name, true) }

    private fun resolve(path: String): UsbFile? {
        var file: UsbFile = fileSystem.rootDirectory
        for (part in path.split('/').filter { it.isNotEmpty() }) file = child(file, part) ?: return null
        return file
    }

    override fun list(path: String): List<Entry> = locked {
        resolve(path)?.takeIf { it.isDirectory }?.listFiles().orEmpty().map {
            Entry(it.name, it.isDirectory, if (it.isDirectory) 0 else it.length, it.lastModified())
        }
    }

    override fun open(path: String): InputStream = locked {
        val stream = UsbFileInputStream(resolve(path) ?: missing(path)).buffered(fileSystem.chunkSize.coerceAtLeast(32 * 1024))
        object : InputStream() {
            override fun read() = locked { stream.read() }
            override fun read(b: ByteArray, off: Int, len: Int) = locked { stream.read(b, off, len) }
            override fun skip(n: Long) = locked { stream.skip(n) }
            override fun close() = locked { stream.close() }
        }
    }

    override fun put(path: String, source: InputStream, size: Long, onBytes: (Long) -> Unit): Unit = locked {
        val folder = resolve(path.substringBeforeLast('/', "")) ?: throw IOException("The folder for $path is missing")
        val name = path.substringAfterLast('/')
        if (child(folder, name) != null) {
            child(folder, name)!!.delete()
            forgetFiles()
            return@locked put(path, source, size, onBytes)
        }
        val file = folder.createFile(name)
        if (size == 0L) return@locked file.close() // it keeps one block; setting the length to 0 would leave it pointing at a free one
        file.length = size // claims the space once instead of growing the file block by block
        // Blocks of whole clusters avoid reading back and rewriting partial ones.
        val block = fileSystem.chunkSize.coerceAtLeast(1) * (128 * 1024 / fileSystem.chunkSize.coerceIn(1, 128 * 1024)).coerceAtLeast(1)
        UsbFileOutputStream(file).use { out -> source.buffered(block).pump(out, block, onBytes) }
    }

    override fun delete(path: String) = locked {
        try {
            resolve(path)?.delete() ?: Unit
        } finally {
            forgetFiles()
        }
    }

    override fun rename(path: String, newName: String) = locked {
        try {
            (resolve(path) ?: missing(path)).name = newName
        } finally {
            forgetFiles()
        }
    }

    override fun makeFolder(path: String) = locked {
        var folder: UsbFile = fileSystem.rootDirectory
        for (part in path.split('/').filter { it.isNotEmpty() }) folder = child(folder, part) ?: folder.createDirectory(part)
    }

    override fun space() = locked { Space(fileSystem.capacity, fileSystem.freeSpace) }

    override fun close() = synchronized(lock) { device?.close() ?: Unit }
}
