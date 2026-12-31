package io.github.vmg265.pspms

import android.app.NotificationManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import io.github.vmg265.pspms.media.Ffmpeg
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Library
import io.github.vmg265.pspms.storage.Connection
import io.github.vmg265.pspms.storage.FileStorage
import io.github.vmg265.pspms.storage.FtpAddress
import io.github.vmg265.pspms.storage.FtpStorage
import io.github.vmg265.pspms.storage.PspStorage
import io.github.vmg265.pspms.storage.SafStorage
import io.github.vmg265.pspms.transfer.Status
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayInputStream
import java.io.File
import kotlin.random.Random

/** What only a real Android can show: the bundled programs, the service, and Android's own storage. */
@RunWith(AndroidJUnit4::class)
class DeviceTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val model get() = (context.applicationContext as App).model

    private fun wait(what: String, seconds: Int = 240, done: () -> Boolean) {
        repeat(seconds * 5) { if (done()) return else Thread.sleep(200) }
        throw AssertionError("Timed out waiting for $what. Log: ${model.log.value}")
    }

    @Test fun syncsToTheDemoPspWithTheBundledFfmpeg() {
        context.startActivity(Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        instrumentation.runOnMainSync { model.connectDemo() }
        wait("the demo PSP") { model.psp.value != null && model.shelves.value.getValue(Kind.AUDIO).files.size >= 12 }
        val samples = model.demo.samples(Ffmpeg.prepare(context)).map { Uri.fromFile(it) }
        instrumentation.runOnMainSync { model.engine.clear(); model.queueFiles(samples) }
        wait("the queue") { model.engine.items.value.size == 4 }
        instrumentation.runOnMainSync { model.sync() }
        wait("the notification", 60) { !model.engine.running.value || context.getSystemService(NotificationManager::class.java).activeNotifications.isNotEmpty() }
        assertTrue("copying shows a notification", model.engine.running.value)
        // Copying has to go on while the user does something else.
        context.startActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        wait("the sync", 1500) { !model.engine.running.value }

        assertEquals("Not a readable media file.", model.engine.items.value.single { it.status == Status.FAILED }.error)
        assertEquals(3, model.engine.items.value.count { it.finished })
        val video = File(model.demo.root, "VIDEO/Harbour walk.mp4")
        assertTrue(Ffmpeg.prepare(context).probe(video).isPspVideo)
        wait("the library") { model.shelves.value.getValue(Kind.AUDIO).files.any { it.title == "Tape Hiss" } }
    }

    @Test fun ytDlpStarts() {
        model.youTube // the engine unpacks Python and yt-dlp on first use
        YoutubeDL.getInstance().init(context)
        val version = YoutubeDL.getInstance().execute(YoutubeDLRequest(emptyList()).addOption("--version"), null, null).out.trim()
        assertTrue(version, version.matches(Regex("20\\d\\d\\..*")))
    }

    private fun checkStorage(storage: PspStorage) {
        val song = Random(1).nextBytes(700_000)
        fun put(path: String, data: ByteArray) = storage.write(path, ByteArrayInputStream(data), data.size.toLong())
        put("MUSIC/初恋 - Test (1).mp3", song)
        assertArrayEquals(song, storage.read("music/初恋 - Test (1).mp3"))
        put("MUSIC/初恋 - Test (1).mp3", byteArrayOf(1, 2, 3))
        assertArrayEquals(byteArrayOf(1, 2, 3), storage.read("MUSIC/初恋 - Test (1).mp3"))
        put("VIDEO/Clip.thm", song) // Android likes to add extensions to types it does not know
        storage.rename("VIDEO/Clip.thm", "Movie.thm")
        assertEquals(listOf("Movie.thm"), storage.list("VIDEO").map { it.name })
        val library = Library(storage)
        library.playlists.create(Kind.AUDIO, "Test list")
        assertEquals(1, library.playlists.add(Kind.AUDIO, "Test list", library.scan(Kind.AUDIO).map { it.path }))
        library.delete(library.scan(Kind.AUDIO))
        assertEquals(emptyList<String>(), library.playlists.read(Kind.AUDIO, "Test list"))
        library.playlists.delete(Kind.AUDIO, "Test list")
        storage.delete("VIDEO/Movie.thm")
        assertEquals(0, storage.list("MUSIC").size + storage.list("VIDEO").size)
        if (storage.connection != Connection.FTP) assertTrue(storage.space()!!.free > 0)
    }

    /** Needs a memory card, such as: adb shell sm set-virtual-disk true, then sm partition disk:… public */
    @Test fun sdCardIsReachedDirectly() {
        val card = model.finder.volumes().firstOrNull { !it.isUsb }
        assumeTrue("a memory card is needed", card?.folder != null)
        checkStorage(FileStorage(card!!.folder!!, "test", card.name, Connection.SD_CARD))
    }

    /**
     * The way USB OTG drives are reached. Connect the card in the app first, so that it has access;
     * from Android 10 on, the test can also give itself access.
     */
    @Test fun documentProviderWorksLikeAPsp() {
        val granted = context.contentResolver.persistedUriPermissions.firstOrNull { it.isWritePermission && DocumentsContract.isTreeUri(it.uri) }?.uri
        if (granted != null) return checkStorage(SafStorage(context, granted, "Card", Connection.USB))
        val card = model.finder.volumes().firstOrNull()
        assumeTrue("a memory card is needed", card != null && Build.VERSION.SDK_INT >= 29)
        instrumentation.uiAutomation.adoptShellPermissionIdentity()
        try {
            checkStorage(SafStorage(context, DocumentsContract.buildTreeDocumentUri("com.android.externalstorage.documents", "${card!!.id}:"), card.name, Connection.USB))
        } finally {
            instrumentation.uiAutomation.dropShellPermissionIdentity()
        }
    }

    /** Run with -e ftp host:port, for a server that accepts psp / secret. */
    @Test fun ftpServerWorksLikeAPsp() {
        val address = FtpAddress.parse(InstrumentationRegistry.getArguments().getString("ftp").orEmpty(), "psp", "secret")
        assumeTrue("an FTP server is needed", address != null)
        checkStorage(FtpStorage(address!!).also { it.connect() })
    }
}
