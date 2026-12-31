package io.github.vmg265.pspms

import io.github.vmg265.pspms.storage.BothTables
import io.github.vmg265.pspms.storage.Cancelled
import io.github.vmg265.pspms.storage.Connection
import io.github.vmg265.pspms.storage.FileStorage
import io.github.vmg265.pspms.storage.FtpAddress
import io.github.vmg265.pspms.storage.FtpStorage
import io.github.vmg265.pspms.storage.PspStorage
import io.github.vmg265.pspms.storage.UsbStorage
import me.jahnen.libaums.core.driver.ByteBlockDevice
import me.jahnen.libaums.core.driver.file.FileBlockDeviceDriver
import me.jahnen.libaums.core.fs.fat32.Fat32FileSystem
import org.apache.ftpserver.FtpServer
import org.apache.ftpserver.FtpServerFactory
import org.apache.ftpserver.ftplet.DefaultFtplet
import org.apache.ftpserver.listener.ListenerFactory
import org.apache.ftpserver.usermanager.impl.BaseUser
import org.apache.ftpserver.usermanager.impl.WritePermission
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import kotlin.random.Random

/** Every way of reaching a PSP has to behave the same, so they all take the same tests. */
@RunWith(RobolectricTestRunner::class)
class StorageTest {
    @get:Rule val folder = TemporaryFolder()
    private var server: FtpServer? = null

    @After fun stop() { server?.stop() }

    private fun PspStorage.put(path: String, data: ByteArray, cancelled: () -> Boolean = { false }) =
        write(path, ByteArrayInputStream(data), data.size.toLong(), cancelled)

    private fun behavesLikeAPsp(storage: PspStorage) {
        assertEquals(emptyList<Any>(), storage.list("MUSIC"))
        val song = Random(1).nextBytes(1_300_000)
        storage.put("MUSIC/初恋 - Song.mp3", song)
        assertArrayEquals(song, storage.read("MUSIC/初恋 - Song.mp3"))
        assertEquals(listOf("初恋 - Song.mp3" to 1_300_000L), storage.list("music").map { it.name to it.size })

        // Replacing with something shorter must not leave the old end behind.
        storage.put("MUSIC/初恋 - Song.mp3", ByteArray(5) { 7 })
        assertArrayEquals(ByteArray(5) { 7 }, storage.read("MUSIC/初恋 - Song.mp3"))

        storage.put("PSP/PLAYLIST/MUSIC/Mix.m3u8", "one".toByteArray())
        assertEquals("one", String(storage.read("psp/playlist/music/Mix.m3u8")))
        assertTrue(storage.find("PSP")!!.isFolder)

        storage.rename("MUSIC/初恋 - Song.mp3", "New name.mp3")
        assertEquals(listOf("New name.mp3"), storage.list("MUSIC").map { it.name })

        var calls = 0
        assertThrows(Cancelled::class.java) { storage.put("MUSIC/Stopped.mp3", song) { ++calls > 2 } }
        assertThrows(IOException::class.java) { storage.read("MUSIC/Missing.mp3") }
        assertEquals(listOf("New name.mp3"), storage.list("MUSIC").map { it.name })

        // Closing a file halfway must not break what comes next.
        storage.put("MUSIC/Long.mp3", song)
        storage.open("MUSIC/Long.mp3").use { it.read(ByteArray(10)) }
        storage.delete("MUSIC/Long.mp3")
        storage.delete("MUSIC/New name.mp3")
        assertEquals(emptyList<Any>(), storage.list("MUSIC"))
        storage.put("VIDEO/Empty.thm", ByteArray(0))
        assertEquals(0L, storage.find("VIDEO/EMPTY.THM")!!.size)
    }

    @Test fun `SD card reached directly`() {
        val storage = FileStorage(folder.newFolder("card"), "sd", "Card", Connection.SD_CARD)
        behavesLikeAPsp(storage)
        assertTrue(storage.space()!!.free > 0)
        folder.root.resolve("card").deleteRecursively()
        assertThrows(IOException::class.java) { storage.list("MUSIC") }
    }

    @Test fun `USB read without Android's help, on a real FAT32 image`() {
        val mkfs = listOf("/sbin/mkfs.vfat", "/usr/sbin/mkfs.vfat").map(::File).firstOrNull { it.exists() }
        assumeTrue("mkfs.vfat is needed to make the image", mkfs != null)
        val image = folder.newFile("stick.img").apply { java.io.RandomAccessFile(this, "rw").use { it.setLength(64L * 1024 * 1024) } }
        assertEquals(0, ProcessBuilder(mkfs!!.path, "-F", "32", "-s", "1", image.path).redirectErrorStream(true).start().apply { inputStream.readBytes() }.waitFor())
        fun open() = UsbStorage({ Fat32FileSystem.read(BothTables(ByteBlockDevice(FileBlockDeviceDriver(image)).apply { init() }))!! }, "PSP")
        behavesLikeAPsp(open())
        assertTrue(open().space()!!.free in 1..64L * 1024 * 1024)
        // Another program must be able to read what was written.
        open().put("MUSIC/Check.mp3", ByteArray(100_000) { 1 })
        open().delete("VIDEO/Empty.thm") // the one thing it stores in its own way
        val fsck = File(mkfs.parentFile, "fsck.vfat")
        if (fsck.exists()) {
            val check = ProcessBuilder(fsck.path, "-n", image.path).redirectErrorStream(true).start()
            val report = check.inputStream.bufferedReader().readText()
            assertEquals(report, 0, check.waitFor())
        }
    }

    private fun startServer(home: File, filter: DefaultFtplet? = null): FtpAddress {
        val factory = FtpServerFactory()
        factory.addListener("default", ListenerFactory().apply { port = 0 }.createListener())
        factory.userManager.save(BaseUser().apply { name = "psp"; password = "secret"; homeDirectory = home.path; authorities = listOf(WritePermission()) })
        filter?.let { factory.ftplets = mapOf("filter" to it) }
        server = factory.createServer().apply { start() }
        return FtpAddress("127.0.0.1", factory.getListener("default").port, "psp", "secret")
    }

    @Test fun `FTP over Wi-Fi`() {
        behavesLikeAPsp(FtpStorage(startServer(folder.newFolder("ftp"))))
    }

    @Test fun `FTP finds the Memory Stick below the top folder`() {
        val home = folder.newFolder("ftp")
        File(home, "ms0:/MUSIC").mkdirs()
        File(home, "ms0:/MUSIC/A.mp3").writeText("x")
        val storage = FtpStorage(startServer(home))
        assertEquals(listOf("A.mp3"), storage.list("MUSIC").map { it.name })
        storage.put("VIDEO/B.mp4", ByteArray(3))
        assertEquals(3L, File(home, "ms0:/VIDEO/B.mp4").length())
    }

    @Test fun `FTP carries on after the PSP drops an idle connection`() {
        val storage = FtpStorage(startServer(folder.newFolder("ftp")))
        storage.put("MUSIC/A.mp3", ByteArray(3))
        fun hangUp() {
            val listener = (server as org.apache.ftpserver.impl.DefaultFtpServer).getListener("default")
            listener.activeSessions.forEach { it.close(true).awaitUninterruptibly() }
        }
        hangUp()
        assertEquals(listOf("A.mp3"), storage.list("MUSIC").map { it.name })
        hangUp()
        storage.put("MUSIC/B.mp3", ByteArray(4))
        assertEquals(4L, storage.find("MUSIC/B.mp3")!!.size)
    }

    @Test fun `FTP mistakes are explained`() {
        val address = startServer(folder.newFolder("ftp"))
        val wrong = assertThrows(IOException::class.java) { FtpStorage(address.copy(password = "no")).connect() }
        assertTrue(wrong.message!!, "password" in wrong.message!!)
        server!!.stop()
        val gone = assertThrows(IOException::class.java) { FtpStorage(address).connect() }
        assertTrue(gone.message!!, "FTP server is running" in gone.message!!)
    }

    @Test fun `FTP addresses are read the way people type them`() {
        assertEquals(FtpAddress("192.168.1.20"), FtpAddress.parse(" 192.168.1.20 "))
        assertEquals(FtpAddress("192.168.1.20", 2121), FtpAddress.parse("ftp://192.168.1.20:2121/ms0:/"))
        assertNull(FtpAddress.parse("192.168.1.20:x"))
        assertNull(FtpAddress.parse(""))
    }
}
