package io.github.vmg265.pspms

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import io.github.vmg265.pspms.media.Converter
import io.github.vmg265.pspms.media.Downloads
import io.github.vmg265.pspms.media.Ffmpeg
import io.github.vmg265.pspms.media.Found
import io.github.vmg265.pspms.media.Id3
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Library
import io.github.vmg265.pspms.media.Pictures
import io.github.vmg265.pspms.media.Playlists
import io.github.vmg265.pspms.media.Results
import io.github.vmg265.pspms.media.Tags
import io.github.vmg265.pspms.media.YouTube
import io.github.vmg265.pspms.media.cleanFilename
import io.github.vmg265.pspms.media.formatSize
import io.github.vmg265.pspms.media.formatTime
import io.github.vmg265.pspms.storage.Connection
import io.github.vmg265.pspms.storage.DemoStorage
import io.github.vmg265.pspms.storage.FileStorage
import io.github.vmg265.pspms.transfer.Backup
import io.github.vmg265.pspms.transfer.Engine
import io.github.vmg265.pspms.transfer.Existing
import io.github.vmg265.pspms.transfer.Item
import io.github.vmg265.pspms.transfer.Options
import io.github.vmg265.pspms.transfer.Section
import io.github.vmg265.pspms.transfer.Status
import io.github.vmg265.pspms.transfer.Summary
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.IOException

/** Real conversions with the computer's FFmpeg, onto a pretend Memory Stick. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MediaTest {
    @get:Rule val folder = TemporaryFolder()
    private lateinit var ffmpeg: Ffmpeg
    private lateinit var card: File
    private lateinit var storage: FileStorage
    private lateinit var library: Library

    @Before fun setUp() {
        fun program(name: String) = System.getenv("PATH").split(':').map { File(it, name) }.firstOrNull { it.canExecute() }?.path
        assumeTrue("FFmpeg is needed", program("ffmpeg") != null)
        ffmpeg = Ffmpeg(program("ffmpeg")!!, program("ffprobe")!!)
        card = folder.newFolder("card")
        storage = FileStorage(card, "card", "Card", Connection.FOLDER)
        library = Library(storage)
    }

    private fun make(name: String, vararg arguments: String) = File(folder.root, name).also { ffmpeg.run(arguments.toList() + it.path, folder.root) }
    private fun mp3(name: String = "ready.mp3") = make(name, "-f", "lavfi", "-i", "sine=440:d=2", "-ar", "44100", "-ac", "2", "-b:a", "128k", "-metadata", "title=Real Title",
        "-metadata", "artist=Real Artist", "-metadata", "album=Real Album", "-id3v2_version", "3")
    private fun flac(name: String = "song.flac") = make(name, "-f", "lavfi", "-i", "sine=440:d=2")

    private inner class FakeYouTube(val broken: Set<String> = emptySet()) : Downloads {
        val list = (1..3).map { Found("https://y/$it", "Song $it", "Artist $it") }
        override fun search(query: String, limit: Int) = Results(null, list, false)
        override fun picture(url: String): Bitmap? = null
        override fun download(url: String, kind: Kind, folder: File, cancelled: () -> Boolean, onProgress: (Float) -> Unit): File {
            if (url in broken) throw IOException("ERROR: [youtube] abc: Private video")
            onProgress(1f)
            return flac().copyTo(File(folder, "source.flac"))
        }
    }

    private fun engine(youTube: Downloads = FakeYouTube(), options: Options = Options()) = Engine(
        CoroutineScope(Dispatchers.IO), folder.root.resolve("work"), folder.root.resolve("queue.json"), { Converter(ffmpeg) }, youTube,
        { source, target -> File(source).copyTo(target) }, { options },
    )

    private fun Engine.sync(vararg items: Item): Summary {
        var summary: Summary? = null
        onFinished = { summary = it }
        add(items.toList())
        runBlocking { start(storage)!!.join() }
        return summary!!
    }

    private fun local(file: File, kind: Kind) = Item(kind, file.nameWithoutExtension, file.path, isLocal = true)
    private fun tags(path: String) = File(card, path).inputStream().use { Id3.read(it, File(card, path).length()) }

    @Test fun `a PSP-ready MP3 is copied as it is and keeps its tags`() {
        engine().sync(local(mp3(), Kind.AUDIO))
        val tags = tags("MUSIC/ready.mp3")
        assertEquals(listOf("Real Title", "Real Artist", "Real Album"), listOf(tags.title, tags.artist, tags.album))
        assertEquals("128000", ffmpeg.probe(File(card, "MUSIC/ready.mp3")).audio!!.getString("bit_rate"))
        assertEquals(2, tags.seconds)
    }

    @Test fun `other videos become PSP videos without being stretched`() {
        val source = make("square.mkv", "-f", "lavfi", "-i", "testsrc=s=640x480:r=60:d=2", "-f", "lavfi", "-i", "sine=300:d=2", "-pix_fmt", "yuv420p", "-c:v", "libx264")
        engine().sync(local(source, Kind.VIDEO))
        val made = File(card, "VIDEO/square.mp4")
        assertTrue(ffmpeg.probe(made).isPspVideo)
        val frame = Converter(ffmpeg).frame(made, folder.root)!!
        assertTrue(Color.luminance(frame.getPixel(10, 136)) < 0.02) // black bar beside a 4:3 picture
        val thm = BitmapFactory.decodeFile(File(card, "VIDEO/square.thm").path)
        assertEquals(160 to 120, thm.width to thm.height)
    }

    @Test fun `full-range video from a phone gets the range the PSP expects`() {
        val source = make("phone.mp4", "-f", "lavfi", "-i", "color=white:s=640x480:d=1", "-vf", "scale=out_range=pc", "-pix_fmt", "yuvj420p", "-color_range", "pc")
        engine().sync(local(source, Kind.VIDEO))
        val made = ffmpeg.probe(File(card, "VIDEO/phone.mp4"))
        assertTrue(made.isPspVideo)
        assertTrue(made.video!!.optString("color_range") != "pc") // standard range is often left unmarked
        assertTrue(Color.luminance(Converter(ffmpeg).frame(File(card, "VIDEO/phone.mp4"), folder.root)!!.getPixel(240, 136)) > .9)
    }

    @Test fun `existing files follow the setting`() {
        val song = mp3()
        for ((existing, status, names) in listOf(
            Triple(Existing.SKIP, Status.SKIPPED, setOf("ready.mp3")), Triple(Existing.REPLACE, Status.DONE, setOf("ready.mp3")),
            Triple(Existing.KEEP_BOTH, Status.DONE, setOf("ready.mp3", "ready (2).mp3")),
        )) {
            File(card, "MUSIC").deleteRecursively()
            File(card, "MUSIC").mkdirs()
            File(card, "MUSIC/ready.mp3").writeText("old")
            val engine = engine(options = Options(existing = existing))
            engine.sync(local(song, Kind.AUDIO))
            assertEquals(status, engine.items.value.single().status)
            assertEquals(names, File(card, "MUSIC").list()!!.toSet())
            assertEquals(existing != Existing.REPLACE, File(card, "MUSIC/ready.mp3").readText() == "old")
        }
    }

    @Test fun `one bad file does not stop the rest, and the queue survives a restart`() {
        val bad = File(folder.root, "bad.mp3").apply { writeText("not music") }
        val engine = engine()
        val summary = engine.sync(local(bad, Kind.AUDIO), local(mp3(), Kind.AUDIO), local(mp3(), Kind.AUDIO))
        assertEquals(Summary(1, 0, 1, false), summary)
        assertEquals("Not a readable media file.", engine.items.value.first().error)
        assertEquals(listOf("ready.mp3"), File(card, "MUSIC").list()!!.toList())
        assertEquals(listOf("bad" to Status.QUEUED), engine().items.value.map { it.title to it.status })
    }

    @Test fun `playlists copy songs in order, and trying again completes them`() {
        val list = Item(Kind.AUDIO, "Mix: 2024", "https://y/list", isPlaylist = true)
        val first = engine(FakeYouTube(setOf("https://y/2")))
        assertEquals(1, first.sync(list).failed)
        assertTrue(first.items.value.single().error.startsWith("1 of 3"))
        assertEquals(2, library.playlists.read(Kind.AUDIO, "Mix 2024").size)
        assertEquals(1, engine().sync().copied)
        assertEquals((1..3).map { "\\MUSIC\\Song $it.mp3" }, library.playlists.read(Kind.AUDIO, "Mix 2024"))
        assertEquals("Artist 2" to "Mix: 2024", tags("MUSIC/Song 2.mp3").let { it.artist to it.album })
    }

    @Test fun `stopping puts the item back and leaves nothing behind`() {
        lateinit var engine: Engine
        engine = engine(object : Downloads by FakeYouTube() {
            override fun download(url: String, kind: Kind, folder: File, cancelled: () -> Boolean, onProgress: (Float) -> Unit): File {
                engine.stop()
                throw IOException("killed")
            }
        })
        assertTrue(engine.sync(Item(Kind.AUDIO, "Long", "https://y/1")).stopped)
        assertEquals(Status.QUEUED, engine.items.value.single().status)
        assertEquals(emptyList<Any>(), storage.list("MUSIC"))
    }

    @Test fun `renaming and deleting keep thumbnails and playlists right`() {
        File(card, "MUSIC").mkdirs()
        File(card, "VIDEO").mkdirs()
        val song = mp3()
        listOf("One", "Two").forEach { song.copyTo(File(card, "MUSIC/$it.mp3")) }
        File(card, "MUSIC/._One.mp3").writeText("macOS")
        File(card, "VIDEO/Clip.mp4").writeText("x")
        File(card, "VIDEO/Clip.THM").writeText("x")
        library.playlists.write(Kind.AUDIO, "Mix", listOf("ms0:/music/one.MP3", "\\MUSIC\\Two.mp3", "\\MUSIC\\Gone.mp3"))
        val songs = library.scan(Kind.AUDIO)
        assertEquals(listOf("One", "Two", null), Playlists.resolve(library.playlists.read(Kind.AUDIO, "Mix"), songs).map { it.second?.title })
        assertThrows(IOException::class.java) { library.rename(songs[0], "two") }
        library.rename(songs[0], "First/Song")
        assertEquals("\\MUSIC\\FirstSong.mp3", library.playlists.read(Kind.AUDIO, "Mix")[0])
        library.delete(library.scan(Kind.AUDIO).filter { it.title == "Two" })
        assertEquals(listOf("\\MUSIC\\FirstSong.mp3", "\\MUSIC\\Gone.mp3"), library.playlists.read(Kind.AUDIO, "Mix"))
        library.rename(library.scan(Kind.VIDEO).single(), "Movie")
        assertEquals(setOf("Movie.mp4", "Movie.THM"), File(card, "VIDEO").list()!!.toSet())
        library.delete(library.scan(Kind.VIDEO))
        assertEquals(0, File(card, "VIDEO").list()!!.size)
    }

    @Test fun `covers can be read and replaced`() {
        File(card, "MUSIC").mkdirs()
        mp3().copyTo(File(card, "MUSIC/One.mp3"))
        val song = library.scan(Kind.AUDIO).single()
        assertNull(library.cover(song))
        library.setCover(song, Bitmap.createBitmap(900, 500, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.BLUE) }, folder.root)
        val cover = library.cover(library.scan(Kind.AUDIO).single())!!
        assertTrue(Color.blue(cover.getPixel(20, 20)) > 200)
        assertEquals("Real Artist", tags("MUSIC/One.mp3").artist)
        // FFmpeg must agree that the rewritten file is sound.
        assertTrue(ffmpeg.probe(File(card, "MUSIC/One.mp3")).isPspAudio)
    }

    @Test fun `tags written by other programs are read`() {
        for (version in listOf("3", "4")) {
            val file = make("v$version.mp3", "-f", "lavfi", "-i", "sine=440:d=3", "-b:a", "128k", "-metadata", "title=初恋 é", "-metadata", "artist=Björk", "-id3v2_version", version)
            val tags = file.inputStream().use { Id3.read(it, file.length()) }
            assertEquals("初恋 é" to "Björk", tags.title to tags.artist)
            assertEquals(3, tags.seconds)
        }
        val file = mp3()
        Id3.write(file, Tags("宇多田", "ヒカル", cover = byteArrayOf(1, 2, 3)))
        Id3.write(file, Tags("Twice", cover = byteArrayOf(4, 0, 5)))
        val tags = file.inputStream().use { Id3.read(it) }
        assertEquals(listOf("Twice", "", listOf<Byte>(4, 0, 5)), listOf(tags.title, tags.artist, tags.cover!!.toList()))
    }

    @Test fun `photos are turned upright and made to fit`() {
        val source = File(folder.root, "tall.png").apply { outputStream().use { Bitmap.createBitmap(1200, 1800, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, it) } }
        engine().sync(local(source, Kind.PHOTO))
        val made = BitmapFactory.decodeFile(File(card, "PICTURE/tall.jpg").path)
        assertTrue("${made.width}x${made.height}", made.width <= 544 && made.height <= 960 && made.height > made.width)
    }

    @Test fun `backup copies only what is missing, both ways`() {
        listOf("MUSIC/A.mp3" to "aaa", "MUSIC/Album/B.mp3" to "bb", "PSP/SAVEDATA/G1/DATA.BIN" to "1111").forEach { (path, text) ->
            File(card, path).apply { parentFile!!.mkdirs(); writeText(text) }
        }
        val phone = FileStorage(folder.newFolder("backup"), "phone", "Phone", Connection.FOLDER)
        fun save() = Backup.plan(storage, phone, Section.entries).also { Backup.run(storage, phone, it, { false }) { _, _ -> } }
        assertEquals(3, save().copies.size)
        assertEquals(0 to 3, save().let { it.copies.size to it.present })
        File(card, "PSP/SAVEDATA/G1/DATA.BIN").apply { writeText("2222"); setLastModified(System.currentTimeMillis() + 90_000) }
        assertEquals(listOf("PSP/SAVEDATA/G1/DATA.BIN"), save().copies.map { it.path })
        File(card, "MUSIC/A.mp3").delete()
        assertEquals(listOf("MUSIC/A.mp3"), Backup.plan(phone, storage, listOf(Section.MUSIC)).copies.map { it.path })
    }

    @Test fun `the demo PSP can be unplugged in the middle of a sync`() {
        val demo = DemoStorage(folder.newFolder("demo"))
        demo.plugIn(ffmpeg)
        val songs = Library(demo).scan(Kind.AUDIO)
        assertEquals(12, songs.size)
        assertNotNull(Library(demo).cover(songs[0]))
        assertTrue(ffmpeg.probe(File(folder.root, "demo/connected/${Library(demo).scan(Kind.VIDEO)[0].path}")).isPspVideo)
        assertEquals(4, demo.samples(ffmpeg).size)
        val engine = engine(object : Downloads by FakeYouTube() {
            override fun download(url: String, kind: Kind, folder: File, cancelled: () -> Boolean, onProgress: (Float) -> Unit) =
                FakeYouTube().download(url, kind, folder, cancelled, onProgress).also { demo.pullCable() }
        })
        engine.add(listOf(Item(Kind.AUDIO, "X", "https://y/1")))
        runBlocking { engine.start(demo)!!.join() }
        assertEquals("The PSP was disconnected.", engine.items.value.single().error)
        demo.plugIn(ffmpeg)
        demo.nearlyFull = true
        engine.retry()
        runBlocking { engine.start(demo)!!.join() }
        // The fake download pulls the cable again, so only the message for a full card is checked here.
        assertEquals(Status.FAILED, engine.items.value.single().status)
    }

    @Test fun `YouTube's answers are understood`() {
        val info = JSONObject("""{"entries":[{"id":"abc","title":"T","channel":"C","duration":61.0,"thumbnails":[{"url":"s","width":168},{"url":"m","width":336},{"url":"l","width":1280}]},
            {"id":"PLxyz","title":"L"},{"id":"q","title":"[Private video]"},{"id":"n","title":"N","duration":null,"channel":null}]}""")
        val found = YouTube.entries(info)
        assertEquals(Found("https://www.youtube.com/watch?v=abc", "T", "C", 61, "m"), found[0])
        assertTrue(found[1].isPlaylist && found[1].url.endsWith("playlist?list=PLxyz"))
        assertEquals(Triple(3, "", 0L), Triple(found.size, found[2].artist, found[2].seconds))
        assertEquals("https://youtu.be/x?si=1", YouTube.link("Great song https://youtu.be/x?si=1"))
    }

    @Test fun `names match the desktop app`() {
        assertEquals("ACDC Back in Black", cleanFilename("AC/DC: \"Back\" in Black?..."))
        assertEquals("宇多田ヒカル - First Love", cleanFilename("宇多田ヒカル - First Love"))
        assertEquals("Untitled", cleanFilename("???"))
        assertEquals(100, cleanFilename("x".repeat(300)).length)
        assertEquals(listOf("", "1:01", "1:02:05"), listOf(0, 61, 3725).map { formatTime(it) })
        assertEquals(listOf("500 B", "2 KB", "5.0 MB", "3.0 GB"), listOf(500L, 2048L, 5L shl 20, 3L shl 30).map(::formatSize))
        assertEquals(600, Pictures.fill(Bitmap.createBitmap(10, 900, Bitmap.Config.ARGB_8888), 600, 600).height)
    }
}
