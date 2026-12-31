package io.github.vmg265.pspms.storage

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream

/** An SD card (or any folder) the phone lets the app reach directly. This is the fastest way. */
open class FileStorage(val root: File, id: String, name: String, connection: Connection) : PspStorage(id, name, connection) {

    /** Follows a path ignoring case, because exFAT and phone storage may be case sensitive. */
    private fun resolve(path: String): File {
        if (!root.isDirectory) throw IOException("The PSP was disconnected.")
        var file = root
        for (part in path.split('/').filter { it.isNotEmpty() }) {
            val exact = File(file, part)
            file = if (exact.exists()) exact else file.listFiles()?.firstOrNull { it.name.equals(part, true) } ?: exact
        }
        return file
    }

    override fun list(path: String): List<Entry> =
        resolve(path).listFiles().orEmpty().map { Entry(it.name, it.isDirectory, it.length(), it.lastModified()) }

    override fun open(path: String): InputStream = resolve(path).takeIf { it.isFile }?.inputStream() ?: missing(path)

    override fun put(path: String, source: InputStream, size: Long, onBytes: (Long) -> Unit) {
        FileOutputStream(resolve(path)).use { out ->
            source.pump(out, onBytes = onBytes)
            out.fd.sync()
        }
    }

    override fun delete(path: String) {
        val file = resolve(path)
        if (file.exists() && !file.delete()) throw IOException("Could not delete ${file.name}")
    }

    override fun rename(path: String, newName: String) {
        val file = resolve(path)
        if (!file.exists()) missing(path)
        if (!file.renameTo(File(file.parentFile, newName))) throw IOException("Could not rename ${file.name}")
    }

    override fun makeFolder(path: String) {
        val folder = resolve(path)
        if (!folder.isDirectory && !folder.mkdirs() && !folder.isDirectory) throw IOException("Could not create the folder $path")
    }

    override fun space(): Space? = if (root.isDirectory) Space(root.totalSpace, root.usableSpace) else null

}
