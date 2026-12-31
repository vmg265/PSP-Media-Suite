package io.github.vmg265.pspms.storage

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.system.Os
import java.io.IOException
import java.io.InputStream

/**
 * A folder the user picked in Android's file picker. This is how USB OTG drives, and SD cards on
 * older phones, are reached without any extra permission.
 */
class SafStorage(private val context: Context, private val tree: Uri, name: String, connection: Connection) :
    PspStorage("saf:$tree", name, connection) {

    private val resolver = context.contentResolver
    private val rootId = DocumentsContract.getTreeDocumentId(tree)

    // Looking up a path costs one query per folder, so found folders are remembered.
    private val folders = java.util.concurrent.ConcurrentHashMap<String, String>()

    private data class Doc(val id: String, val entry: Entry)

    private fun uri(id: String) = DocumentsContract.buildDocumentUriUsingTree(tree, id)

    private fun children(id: String): List<Doc> {
        val columns = arrayOf(
            Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE,
            Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED,
        )
        val cursor = resolver.query(DocumentsContract.buildChildDocumentsUriUsingTree(tree, id), columns, null, null, null)
            ?: throw IOException("The PSP was disconnected.")
        return cursor.use {
            buildList {
                while (it.moveToNext()) {
                    val folder = it.getString(2) == Document.MIME_TYPE_DIR
                    add(Doc(it.getString(0), Entry(it.getString(1) ?: continue, folder, it.getLong(3), it.getLong(4))))
                }
            }
        }
    }

    private fun folderId(path: String): String? {
        val parts = path.split('/').filter { it.isNotEmpty() }
        var id = rootId
        var walked = ""
        for (part in parts) {
            walked = "$walked/${part.lowercase()}"
            id = folders[walked] ?: children(id).firstOrNull { it.entry.isFolder && it.entry.name.equals(part, true) }?.id
                ?.also { folders[walked] = it } ?: return null
        }
        return id
    }

    private fun doc(path: String): Doc? {
        val folder = folderId(path.substringBeforeLast('/', "")) ?: return null
        return children(folder).firstOrNull { it.entry.name.equals(path.substringAfterLast('/'), true) }
    }

    override fun list(path: String): List<Entry> = guarded { folderId(path)?.let { id -> children(id).map { it.entry } } ?: emptyList() }

    override fun open(path: String): InputStream =
        guarded { resolver.openInputStream(uri((doc(path) ?: missing(path)).id)) ?: missing(path) }

    override fun put(path: String, source: InputStream, size: Long, onBytes: (Long) -> Unit) = guarded {
        val existing = doc(path)
        val target = existing?.let { uri(it.id) } ?: run {
            val folder = folderId(path.substringBeforeLast('/', "")) ?: throw IOException("The folder for $path is missing")
            // A plain binary type keeps Android from adding its own extension to the name.
            DocumentsContract.createDocument(resolver, uri(folder), "application/octet-stream", path.substringAfterLast('/'))
                ?: throw IOException("Could not create ${path.substringAfterLast('/')}")
        }
        resolver.openFileDescriptor(target, "wt")?.use { fd ->
            java.io.FileOutputStream(fd.fileDescriptor).let { out ->
                source.pump(out, onBytes = onBytes)
                runCatching { fd.fileDescriptor.sync() }
            }
        } ?: throw IOException("Could not write ${path.substringAfterLast('/')}")
        Unit
    }

    override fun delete(path: String) = guarded {
        doc(path)?.let { if (!DocumentsContract.deleteDocument(resolver, uri(it.id))) throw IOException("Could not delete ${it.entry.name}") }
        Unit
    }

    override fun rename(path: String, newName: String) = guarded {
        DocumentsContract.renameDocument(resolver, uri((doc(path) ?: missing(path)).id), newName)
        Unit
    }

    override fun makeFolder(path: String) = guarded {
        var parent = ""
        for (part in path.split('/').filter { it.isNotEmpty() }) {
            val here = if (parent.isEmpty()) part else "$parent/$part"
            if (folderId(here) == null) {
                DocumentsContract.createDocument(resolver, uri(folderId(parent)!!), Document.MIME_TYPE_DIR, part)
                    ?: throw IOException("Could not create the folder $here")
            }
            parent = here
        }
    }

    override fun space(): Space? = runCatching {
        resolver.openFileDescriptor(uri(rootId), "r")?.use { fd ->
            val stat = Os.fstatvfs(fd.fileDescriptor)
            Space(stat.f_blocks * stat.f_frsize, stat.f_bavail * stat.f_frsize)
        }
    }.getOrNull()

    /** Providers report a pulled cable in many ways; all of them mean the same thing here. */
    private fun <T> guarded(work: () -> T): T = try {
        work()
    } catch (e: SecurityException) {
        throw IOException("The app no longer has access to this storage. Connect it again.", e)
    } catch (e: IllegalArgumentException) {
        folders.clear()
        throw IOException("The PSP was disconnected.", e)
    } catch (e: IllegalStateException) {
        throw IOException("The PSP was disconnected.", e)
    }
}
