package io.github.vmg265.pspms.storage

import org.apache.commons.net.ftp.FTP
import org.apache.commons.net.ftp.FTPClient
import org.apache.commons.net.ftp.FTPReply
import java.io.FileNotFoundException
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.time.Duration
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

data class FtpAddress(val host: String, val port: Int = 21, val user: String = "", val password: String = "") {
    override fun toString() = if (port == 21) host else "$host:$port"

    companion object {
        /** Accepts what people type: "192.168.1.20", "192.168.1.20:2121" or "ftp://192.168.1.20/". */
        fun parse(text: String, user: String = "", password: String = ""): FtpAddress? {
            val bare = text.trim().removePrefix("ftp://").substringBefore('/')
            val host = bare.substringBefore(':')
            val port = if (':' in bare) bare.substringAfter(':').toIntOrNull() ?: return null else 21
            if (host.isBlank() || host.any { it.isWhitespace() } || port !in 1..65535) return null
            return FtpAddress(host, port, user, password)
        }
    }
}

/**
 * A PSP running an FTP server, over Wi-Fi.
 *
 * Homebrew servers are small and forgiving of little: they take one connection, drop idle ones, and
 * show the Memory Stick under different names. So there is a single connection behind a lock, it is
 * reopened once when it has gone stale, and the Memory Stick is searched for.
 */
class FtpStorage(private val address: FtpAddress) :
    PspStorage("ftp:$address", "PSP at $address", Connection.FTP) {

    private var client: FTPClient? = null
    private var root = ""
    private val lock = ReentrantLock()
    private val folders = HashMap<String, String>()

    /** Connects and finds the Memory Stick, so mistakes show up right away. */
    fun connect() = lock.withLock { connected(); Unit }

    private fun connected(): FTPClient {
        client?.takeIf { it.isConnected }?.let { return it }
        val ftp = FTPClient().apply {
            connectTimeout = 8_000
            defaultTimeout = 15_000
            controlEncoding = "UTF-8"
            setDataTimeout(Duration.ofSeconds(20))
            setControlKeepAliveTimeout(Duration.ofSeconds(20))
            bufferSize = 64 * 1024
        }
        try {
            ftp.connect(address.host, address.port)
            if (!FTPReply.isPositiveCompletion(ftp.replyCode)) throw IOException("The PSP refused the connection.")
            if (!ftp.login(address.user.ifEmpty { "anonymous" }, address.password.ifEmpty { "psp" })) {
                throw IOException("The PSP did not accept this user name and password.")
            }
            ftp.enterLocalPassiveMode()
            ftp.setFileType(FTP.BINARY_FILE_TYPE)
            root = findMemoryStick(ftp)
        } catch (e: Exception) {
            runCatching { ftp.disconnect() }
            throw explain(e)
        }
        client = ftp
        return ftp
    }

    private fun findMemoryStick(ftp: FTPClient): String {
        val start = ftp.printWorkingDirectory()?.trimEnd('/').orEmpty()
        val candidates = listOf(start, "", "/ms0:", "ms0:", "/ms0", "/ef0:", "/ef0").distinct()
        val markers = setOf("MUSIC", "VIDEO", "PSP", "PICTURE", "ISO", "SEPLUGINS")
        return candidates.firstOrNull { path -> names(ftp, path).any { it.uppercase() in markers } }
            // A freshly formatted card has none of the folders yet: use ms0: if there is one.
            ?: names(ftp, "").firstOrNull { it.trimEnd(':').equals("ms0", true) }?.let { "/$it" }
            ?: start
    }

    private fun names(ftp: FTPClient, path: String): List<String> =
        runCatching { ftp.listFiles("$path/").mapNotNull { it?.name } }.getOrDefault(emptyList())

    /** Runs a command; a connection the PSP has dropped in the meantime is opened again once. */
    private fun <T> ask(work: (FTPClient) -> T): T = lock.withLock {
        val wasOpen = client != null
        try {
            work(connected())
        } catch (e: Cancelled) {
            drop()
            throw e
        } catch (e: IOException) {
            drop()
            if (!wasOpen || e is Refused || e is FileNotFoundException) throw explain(e)
            try {
                work(connected())
            } catch (again: IOException) {
                drop()
                throw explain(again)
            }
        }
    }

    private class Refused(message: String) : IOException(message)

    private fun drop() {
        runCatching { client?.disconnect() }
        client = null
        folders.clear()
    }

    private fun check(ok: Boolean, ftp: FTPClient, what: String) {
        if (!ok) throw Refused("The PSP could not $what: ${ftp.replyString?.trim() ?: "no answer"}")
    }

    /**
     * The real path on the PSP. Folder names are matched whatever their case and remembered; file
     * names are left alone, because the Memory Stick itself ignores case.
     */
    private fun resolve(ftp: FTPClient, path: String, folder: Boolean = false): String {
        val parts = path.split('/').filter { it.isNotEmpty() }
        var here = root
        var walked = ""
        for ((n, part) in parts.withIndex()) {
            if (n == parts.lastIndex && !folder) return "$here/$part"
            walked = "$walked/${part.lowercase()}"
            val found = folders[walked] ?: names(ftp, here).firstOrNull { it.equals(part, true) }?.also { folders[walked] = it }
            here = "$here/${found ?: part}"
        }
        return here.ifEmpty { "/" }
    }

    override fun list(path: String): List<Entry> = ask { ftp ->
        ftp.listFiles("${resolve(ftp, path, folder = true).trimEnd('/')}/").filterNotNull().filter { it.name != "." && it.name != ".." }.map {
            Entry(it.name, it.isDirectory, it.size.coerceAtLeast(0), it.timestamp?.timeInMillis ?: 0)
        }
    }

    /** The PSP has one connection, so it stays locked until this stream is closed by the same thread. */
    override fun open(path: String): InputStream {
        lock.lock()
        try {
            val (ftp, stream) = ask { ftp -> ftp to (ftp.retrieveFileStream(resolve(ftp, path)) ?: missing(path)) }
            return object : FilterInputStream(stream) {
                private var ended = false
                private var closed = false
                override fun read() = super.read().also { if (it < 0) ended = true }
                override fun read(b: ByteArray, off: Int, len: Int) = super.read(b, off, len).also { if (it < 0) ended = true }
                override fun close() {
                    if (closed) return
                    closed = true
                    try {
                        runCatching { super.close() }
                        // Stopping halfway leaves the PSP still sending, so that connection is given up.
                        if (!ended || runCatching { ftp.completePendingCommand() }.isFailure) drop()
                    } finally {
                        lock.unlock()
                    }
                }
            }
        } catch (e: Throwable) {
            lock.unlock()
            throw e
        }
    }

    override fun put(path: String, source: InputStream, size: Long, onBytes: (Long) -> Unit) = lock.withLock {
        // Not retried like the other commands: part of the source has already been read by then.
        val ftp = if (runCatching { client?.sendNoOp() }.getOrNull() == true) client!! else { drop(); connected() }
        try {
            val out = ftp.storeFileStream(resolve(ftp, path)) ?: throw Refused("The PSP could not save the file: ${ftp.replyString?.trim()}")
            out.use { source.pump(it, 32 * 1024, onBytes) }
            check(ftp.completePendingCommand(), ftp, "save the file")
        } catch (e: IOException) {
            drop()
            throw if (e is Cancelled) e else explain(e)
        }
    }

    override fun delete(path: String) = ask { ftp ->
        if (!ftp.deleteFile(resolve(ftp, path)) && find(path) != null) throw Refused("The PSP could not delete the file.")
    }

    override fun rename(path: String, newName: String) = ask { ftp ->
        val from = resolve(ftp, path)
        check(ftp.rename(from, "${from.substringBeforeLast('/')}/$newName"), ftp, "rename the file")
    }

    override fun makeFolder(path: String) = ask { ftp ->
        var here = ""
        for (part in path.split('/').filter { it.isNotEmpty() }) {
            here = if (here.isEmpty()) part else "$here/$part"
            val real = resolve(ftp, here, folder = true)
            if ("/${here.lowercase()}" !in folders) {
                check(ftp.makeDirectory(real), ftp, "create the folder $here")
            }
        }
    }

    override fun space(): Space? = null

    override fun close() = lock.withLock {
        runCatching { client?.logout() }
        drop()
    }

    private fun explain(e: Exception): IOException = when (e) {
        is Refused, is Cancelled -> e as IOException
        is UnknownHostException -> IOException("There is no device called ${address.host} on this network.", e)
        is SocketTimeoutException -> IOException("The PSP at $address did not answer. Check that its FTP server is running and both are on the same Wi-Fi.", e)
        is SocketException -> IOException("Could not reach the PSP at $address. Check that its FTP server is running and both are on the same Wi-Fi.", e)
        is IOException -> e
        else -> IOException(e.message ?: "The FTP connection failed.", e)
    }

    companion object {
        /** Looks for FTP servers on the phone's Wi-Fi network, so nobody has to type an address. */
        fun scan(ownAddress: String, ports: List<Int> = listOf(21, 2121), timeout: Int = 700): List<FtpAddress> {
            val network = ownAddress.substringBeforeLast('.')
            val pool = java.util.concurrent.Executors.newFixedThreadPool(48)
            try {
                return (1..254).map { "$network.$it" }.filter { it != ownAddress }.flatMap { host -> ports.map { FtpAddress(host, it) } }
                    .map { address ->
                        pool.submit<FtpAddress?> {
                            runCatching {
                                Socket().use { s ->
                                    s.connect(InetSocketAddress(address.host, address.port), timeout)
                                    s.soTimeout = 1500
                                    address.takeIf { s.getInputStream().bufferedReader().readLine()?.startsWith("220") == true }
                                }
                            }.getOrNull()
                        }
                    }.mapNotNull { it.get() }
            } finally {
                pool.shutdownNow()
            }
        }
    }
}
