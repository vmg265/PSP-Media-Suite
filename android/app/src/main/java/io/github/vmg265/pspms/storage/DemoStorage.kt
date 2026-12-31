package io.github.vmg265.pspms.storage

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import io.github.vmg265.pspms.media.Ffmpeg
import io.github.vmg265.pspms.media.Id3
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Pictures
import io.github.vmg265.pspms.media.Playlists
import io.github.vmg265.pspms.media.Tags
import java.io.File
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

/** A pretend PSP: a real folder with sample media, whose size and cable are made up. */
class DemoStorage(private val base: File) : FileStorage(File(base, "connected"), "demo", "PSP-3000", Connection.DEMO) {
    var nearlyFull = false

    override fun space(): Space? {
        if (!root.isDirectory) return null
        val total = 8L * 1024 * 1024 * 1024
        val used = root.walkBottomUp().filter { it.isFile }.sumOf { it.length() }
        return Space(total, if (nearlyFull) 3L * 1024 * 1024 else total * 36 / 100 - used)
    }

    /** Takes the folder away, as a pulled cable does, even in the middle of a sync. */
    fun pullCable() {
        val away = File(base, "unplugged")
        away.deleteRecursively()
        root.renameTo(away)
    }

    /** Plugs it in, making the sample media the first time. */
    fun plugIn(ffmpeg: Ffmpeg) {
        if (root.isDirectory) return
        val away = File(base, "unplugged")
        if (away.isDirectory) {
            away.renameTo(root)
            return
        }
        val card = File(base, "new").apply { deleteRecursively() } // so a half-made card is never used
        listOf("MUSIC", "VIDEO", "PICTURE", "PSP/PLAYLIST/MUSIC", "PSP/PLAYLIST/VIDEO", "PSP/SAVEDATA/DEMO00001").forEach { File(card, it).mkdirs() }
        val tone = File(card, "tone.mp3")
        ffmpeg.run(listOf("-f", "lavfi", "-i", "sine=220:d=30", "-af", "volume=0.05", "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "128k", tone.path), card)
        SONGS.forEachIndexed { n, (title, artist) ->
            val song = tone.copyTo(File(card, "MUSIC/$title.mp3"))
            Id3.write(song, Tags(title, artist, "Demo songs", if (title == "Save Point") null else Pictures.jpeg(art(n, 600), 85)))
        }
        tone.delete()
        VIDEOS.forEachIndexed { n, title ->
            val still = File(card, "still.jpg").apply { writeBytes(Pictures.jpeg(Pictures.fill(art(n + 7, 600), 480, 272), 90)) }
            ffmpeg.run(listOf("-loop", "1", "-framerate", "10", "-t", "5", "-i", still.path, "-c:v", "libx264", "-preset", "ultrafast", "-profile:v", "baseline",
                "-level", "3.0", "-pix_fmt", "yuv420p", File(card, "VIDEO/$title.mp4").path), card)
            File(card, "VIDEO/$title.thm").writeBytes(Pictures.thumbnail(art(n + 7, 600)))
            still.delete()
        }
        repeat(6) { File(card, "PICTURE/Photo ${it + 1}.jpg").writeBytes(Pictures.jpeg(Pictures.fill(art(it + 3, 960), 960, 544), 88)) }
        val songs = SONGS.map { Playlists.line("${Kind.AUDIO.folder}/${it.first}.mp3") }
        File(card, "PSP/PLAYLIST/MUSIC/Bus ride.m3u8").writeText((songs.take(6) + "\\MUSIC\\A song that was deleted.mp3").joinToString("\n"))
        File(card, "PSP/PLAYLIST/MUSIC/Late night.m3u8").writeText(songs.drop(6).take(4).joinToString("\n"))
        File(card, "PSP/SAVEDATA/DEMO00001/DATA.BIN").writeBytes(ByteArray(4096))
        card.renameTo(root)
    }

    /** Files for the queue: each kind of media, some that need converting, and one that fails. */
    fun samples(ffmpeg: Ffmpeg): List<File> {
        val folder = File(base, "files")
        if (!folder.isDirectory) {
            val making = File(base, "files.new").apply { deleteRecursively(); mkdirs() }
            File(making, "Beach.png").outputStream().use { art(5, 1200).compress(Bitmap.CompressFormat.PNG, 100, it) }
            File(making, "Damaged file.mp3").writeText("This is not music, so it shows what a failed item looks like.")
            ffmpeg.run(listOf("-f", "lavfi", "-i", "sine=262:d=60", "-af", "volume=0.05", File(making, "Tape Hiss.flac").path), making)
            val still = File(making, "still.jpg").apply { writeBytes(Pictures.jpeg(Pictures.fill(art(0, 960), 640, 480), 90)) }
            ffmpeg.run(listOf("-loop", "1", "-framerate", "50", "-t", "6", "-i", still.path, "-f", "lavfi", "-i", "sine=196:d=6", "-c:v", "libx264",
                "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", File(making, "Harbour walk.mp4").path), making)
            still.delete()
            making.renameTo(folder)
        }
        return folder.listFiles().orEmpty().sortedBy { it.name }
    }

    companion object {
        private val SONGS = listOf(
            "Blue Hour in Kyoto" to "Mio Arai", "Onyx" to "Cold Harbour", "初恋の駅" to "新井ミオ", "Ferris" to "The Verandas",
            "Glass Elevator" to "The Verandas", "Low Orbit" to "Kestrel", "Marigold" to "Ana Ferreira", "Night Drive" to "Halcyon Rd.",
            "Paper Lanterns" to "Mio Arai", "Save Point" to "null pointer", "Sunday Static" to "Halcyon Rd.", "Terminal Velocity" to "Kestrel",
        )
        private val VIDEOS = listOf("Coast road", "Skate tape 04", "Studio session")
        private val PALETTES = listOf(
            "17324d f4a259 f6e7cb", "101113 e8e6df 7d7a72", "f1c6c0 b3394c 2b1820", "0c7c74 ffd25e f3f0e4", "d9e4e1 2f5d62 f28f5b", "20124d ff6f59 ffd6a5",
            "f2a900 7a2e0e fff3d1", "0b0f2a e4387b 37c2d8", "e64a2e fbe6c2 5b1a12", "1e4d2b c5e063 f0f4dc", "c9c3e6 40356f f7efe3", "8c1c13 f3c98b e9e3d5",
        ).map { row -> row.split(' ').map { Color.parseColor("#$it") } }

        /** The same made-up record sleeves as the desktop app's demo PSP. */
        fun art(n: Int, size: Int): Bitmap {
            val (ground, ink, extra) = PALETTES[n % PALETTES.size]
            val picture = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(picture).apply { drawColor(ground); scale(size / 1200f, size / 1200f) }
            val fill = Paint(Paint.ANTI_ALIAS_FLAG)
            fun fill(color: Int) = fill.apply { this.color = color; style = Paint.Style.FILL }
            fun line(color: Int, width: Float) = fill.apply { this.color = color; style = Paint.Style.STROKE; strokeWidth = width }
            val c = 600f
            when (n % 6) {
                0 -> {
                    canvas.drawCircle(c, 720f, 300f, fill(ink))
                    repeat(7) { canvas.drawRect(0f, 760f + it * 62, 1200f, 772f + it * 66, fill(ground)) }
                    canvas.drawRect(0f, 1090f, 1200f, 1200f, fill(extra))
                }
                1 -> repeat(9) { canvas.drawCircle(c, c, 70f + it * 58, line(if (it % 3 != 0) ink else extra, 16f)) }
                2 -> {
                    repeat(8) { canvas.drawCircle(c + 230 * cos(it * Math.PI / 4).toFloat(), c + 230 * sin(it * Math.PI / 4).toFloat(), 165f, fill(ink)) }
                    canvas.drawCircle(c, c, 130f, fill(extra))
                }
                3 -> {
                    canvas.drawCircle(c, c, 345f, line(ink, 52f))
                    repeat(8) {
                        val x = c + 370 * cos(it * Math.PI / 4).toFloat()
                        val y = c + 370 * sin(it * Math.PI / 4).toFloat()
                        canvas.drawLine(c, c, x, y, line(ink, 22f))
                        canvas.drawCircle(x, y, 74f, fill(extra))
                    }
                }
                4 -> Random(n).let { random -> repeat(7) { canvas.drawRect(90f + it * 150, random.nextInt(260, 860).toFloat(), 200f + it * 150, 1200f, fill(if (it % 2 == 1) ink else extra)) } }
                else -> Random(n).let { random ->
                    repeat(26) { canvas.drawCircle(random.nextInt(1200).toFloat(), random.nextInt(1200).toFloat(), 7f, fill(extra)) }
                    canvas.drawCircle(c, c, 280f, fill(ink))
                    canvas.drawLine(90f, c + 190, 1110f, c - 190, line(extra, 34f))
                }
            }
            return picture
        }
    }
}
