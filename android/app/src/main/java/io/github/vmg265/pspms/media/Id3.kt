package io.github.vmg265.pspms.media

import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.File
import java.io.InputStream

class Tags(val title: String = "", val artist: String = "", val album: String = "", val cover: ByteArray? = null, val seconds: Int = 0)

/** Reads ID3v2 tags, and writes version 2.3, the one the PSP understands. */
object Id3 {
    private const val MAX_TAG = 12 * 1024 * 1024

    /**
     * Reads only the start of the file, which matters over USB and Wi-Fi.
     * [size] is the length of the whole file, used to work out how long the song is.
     */
    fun read(input: InputStream, size: Long = 0): Tags {
        val data = DataInputStream(input.buffered(64 * 1024))
        val head = ByteArray(10)
        try {
            data.readFully(head)
        } catch (_: java.io.EOFException) {
            return Tags()
        }
        if (!head.startsWith("ID3")) return Tags(seconds = duration(head + data.readUpTo(4096), size))
        val length = sevenBit(head, 6)
        if (length > MAX_TAG) return Tags()
        val body = ByteArray(length).also { runCatching { data.readFully(it) } }
        val frames = parse(body, head[3].toInt(), head[5].toInt())
        val seconds = duration(runCatching { data.readUpTo(4096) }.getOrDefault(ByteArray(0)), size - length - 10)
        return Tags(
            text(frames["TIT2"] ?: frames["TT2"]), text(frames["TPE1"] ?: frames["TP1"]), text(frames["TALB"] ?: frames["TAL"]),
            (frames["APIC"] ?: frames["PIC"])?.let { picture(it, short = "PIC" in frames) }, seconds,
        )
    }

    /** Replaces the file's tag. */
    fun write(file: File, tags: Tags) {
        val body = ByteArrayOutputStream()
        fun frame(id: String, content: ByteArray) {
            body.write(id.toByteArray(Charsets.ISO_8859_1))
            body.write(byteArrayOf((content.size shr 24).toByte(), (content.size shr 16).toByte(), (content.size shr 8).toByte(), content.size.toByte(), 0, 0))
            body.write(content)
        }
        // Encoding 1 is UTF-16 with a byte order mark: version 2.3 has no UTF-8.
        fun words(id: String, value: String) {
            if (value.isNotEmpty()) frame(id, byteArrayOf(1, 0xFF.toByte(), 0xFE.toByte()) + value.toByteArray(Charsets.UTF_16LE) + byteArrayOf(0, 0))
        }
        words("TIT2", tags.title)
        words("TPE1", tags.artist)
        words("TALB", tags.album)
        tags.cover?.let { frame("APIC", byteArrayOf(0) + "image/jpeg".toByteArray() + byteArrayOf(0, 3) + "Cover".toByteArray() + byteArrayOf(0) + it) }

        val untagged = File(file.path + ".tag")
        file.inputStream().use { input ->
            input.skipFully(tagLength(file))
            untagged.outputStream().buffered().use { out ->
                val n = body.size()
                out.write("ID3".toByteArray() + byteArrayOf(3, 0, 0, (n shr 21 and 127).toByte(), (n shr 14 and 127).toByte(), (n shr 7 and 127).toByte(), (n and 127).toByte()))
                body.writeTo(out)
                input.copyTo(out)
            }
        }
        if (!untagged.renameTo(file)) {
            untagged.copyTo(file, overwrite = true)
            untagged.delete()
        }
    }

    private fun tagLength(file: File): Long = file.inputStream().use {
        val head = it.readUpTo(10)
        if (head.size == 10 && head.startsWith("ID3")) 10L + sevenBit(head, 6) + (if (head[5].toInt() and 0x10 != 0) 10 else 0) else 0
    }

    private fun parse(raw: ByteArray, version: Int, flags: Int): Map<String, ByteArray> {
        val body = if (flags and 0x80 != 0) resync(raw) else raw
        val short = version == 2
        val header = if (short) 6 else 10
        var at = 0
        if (!short && flags and 0x40 != 0 && body.size > 4) at = if (version == 4) sevenBit(body, 0) else 4 + bigEndian(body, 0, 4)
        val frames = LinkedHashMap<String, ByteArray>()
        while (at + header <= body.size && body[at] != 0.toByte()) {
            val id = String(body, at, if (short) 3 else 4, Charsets.ISO_8859_1)
            val length = when (version) {
                2 -> bigEndian(body, at + 3, 3)
                4 -> sevenBit(body, at + 4)
                else -> bigEndian(body, at + 4, 4)
            }
            at += header
            if (length <= 0 || at + length > body.size) break
            frames.putIfAbsent(id, body.copyOfRange(at, at + length))
            at += length
        }
        return frames
    }

    private fun resync(data: ByteArray): ByteArray {
        val out = ByteArrayOutputStream(data.size)
        var i = 0
        while (i < data.size) {
            out.write(data[i].toInt())
            if (data[i] == 0xFF.toByte() && i + 1 < data.size && data[i + 1] == 0.toByte()) i++
            i++
        }
        return out.toByteArray()
    }

    private fun text(frame: ByteArray?): String {
        if (frame == null || frame.size < 2) return ""
        return decode(frame, 1, frame.size, frame[0].toInt()).substringBefore('\u0000').trim()
    }

    private fun decode(data: ByteArray, from: Int, to: Int, encoding: Int): String = String(
        data, from, to - from,
        when (encoding) { 1 -> Charsets.UTF_16; 2 -> Charsets.UTF_16BE; 3 -> Charsets.UTF_8; else -> Charsets.ISO_8859_1 },
    )

    private fun picture(frame: ByteArray, short: Boolean): ByteArray? {
        var at = if (short) 4 else frame.indexOf(0, 1) + 1
        at++ // picture type
        if (at <= 1 || at >= frame.size) return null
        if (frame[0].toInt() in 1..2) { // a UTF-16 description ends with two zeros on an even position
            while (at + 1 < frame.size && (frame[at] != 0.toByte() || frame[at + 1] != 0.toByte())) at += 2
            at += 2
        } else {
            at = frame.indexOf(0, at) + 1
        }
        return if (at in 1 until frame.size) frame.copyOfRange(at, frame.size) else null
    }

    private val bitratesV1 = intArrayOf(0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
    private val bitratesV2 = intArrayOf(0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)

    /** Length in seconds from the first audio frame: exact with a Xing header, else from the bitrate. */
    internal fun duration(audio: ByteArray, size: Long): Int {
        var i = 0
        while (i + 4 < audio.size && !(audio[i] == 0xFF.toByte() && audio[i + 1].toInt() and 0xE6 == 0xE2)) i++
        if (i + 40 > audio.size) return 0
        val b1 = audio[i + 1].toInt()
        val b2 = audio[i + 2].toInt() and 0xFF
        val v1 = b1 shr 3 and 3 == 3
        val kbps = (if (v1) bitratesV1 else bitratesV2).getOrElse(b2 shr 4) { 0 }
        val rate = intArrayOf(44100, 48000, 32000).getOrElse(b2 shr 2 and 3) { return 0 } / (if (v1) 1 else if (b1 shr 3 and 3 == 2) 2 else 4)
        val mono = audio[i + 3].toInt() shr 6 and 3 == 3
        val xing = i + 4 + (if (v1) (if (mono) 17 else 32) else (if (mono) 9 else 17))
        if (xing + 12 <= audio.size) {
            val mark = String(audio, xing, 4, Charsets.ISO_8859_1)
            if ((mark == "Xing" || mark == "Info") && audio[xing + 7].toInt() and 1 != 0) {
                return (bigEndian(audio, xing + 8, 4).toLong() * (if (v1) 1152 else 576) / rate).toInt()
            }
        }
        return if (kbps > 0) (size * 8 / 1000 / kbps).toInt() else 0
    }

    private fun sevenBit(b: ByteArray, at: Int) = (0..3).fold(0) { n, i -> n shl 7 or (b[at + i].toInt() and 127) }
    private fun bigEndian(b: ByteArray, at: Int, count: Int) = (0 until count).fold(0) { n, i -> n shl 8 or (b[at + i].toInt() and 255) }
    private fun ByteArray.startsWith(text: String) = size >= text.length && text.indices.all { this[it] == text[it].code.toByte() }
    private fun ByteArray.indexOf(value: Int, from: Int): Int = (from until size).firstOrNull { this[it] == value.toByte() } ?: -1

    private fun InputStream.readUpTo(count: Int): ByteArray {
        val buffer = ByteArray(count)
        var got = 0
        while (got < count) {
            val n = read(buffer, got, count - got)
            if (n < 0) break
            got += n
        }
        return buffer.copyOf(got)
    }

    private fun InputStream.skipFully(count: Long) {
        var left = count
        while (left > 0) {
            val n = skip(left)
            if (n > 0) left -= n else if (read() < 0) return else left--
        }
    }
}
